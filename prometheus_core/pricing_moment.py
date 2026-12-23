"""When to price each contract: this week's tonnes, the CBOT levels to act on, and the reasons.

Nobody can know the best moment in advance, so this is a plan and not a forecast. It starts from an even weekly pace
that finishes before the pricing date, goes faster or slower for reasons it can name (market signals, where the price
stands, the break-even against local), and sets limits for the rest from the normal size of price moves.
``replay`` checks the price-based part of the rule on past prices. Pure logic: no Tk, no network.
"""
from __future__ import annotations

import datetime as dt
import math
import re

from .market_brief import EVENTS, date_text
from .pricing_radar import LOT_MT, is_business_day, trading_days_left

SPARE_DAYS = 3          # trading days kept free before the pricing date
LOOK_AHEAD = 20         # trading days the limits are meant for
LOW, MID, CAP = 1.0, 0.5, 0.75          # distance of the limits, in normal moves over that time


# ── price history ────────────────────────────────────────────────────────
def returns(closes):
    """Daily log changes from (date, close, contract month) rows; 0 on a day the front month changes."""
    out = []
    for a, b in zip(closes, closes[1:]):
        out.append(math.log(b[1] / a[1]) if a[2] == b[2] else 0.0)
    return out


def level_index(rets):
    """Roll-free price index (1.0 at the start)."""
    x, out = 0.0, [1.0]
    for r in rets:
        x += r
        out.append(math.exp(x))
    return out


def price_view(index, rets):
    """What the price itself says at the end of the series: {place 0..1 in six months, trend −1/0/+1, sigma per day}."""
    if len(index) < 60:
        return None
    half = index[-126:]
    lo, hi = min(half), max(half)
    last, a, b = index[-1], sum(index[-50:]) / 50, sum(index[-200:]) / min(200, len(index))
    recent = rets[-60:]
    return {"place": (last - lo) / (hi - lo) if hi > lo else 0.5,
            "trend": 1 if last > a > b else -1 if last < a < b else 0,
            "sigma": math.sqrt(sum(r * r for r in recent) / len(recent))}


# ── the pace ─────────────────────────────────────────────────────────────
def pace(days_left, lean=0.0, place=None, margin=None):
    """(share of the open tonnes to price this week, even share, reasons). ``lean``: −2..+2, plus = higher prices
    likely, and signals only tilt the pace because nothing proves they are right; ``margin``: distance to the break-even with local in normal four-week moves (plus = import is cheaper)."""
    weeks = max(1, math.ceil((days_left - SPARE_DAYS) / 5))
    even = 1.0 / weeks
    if days_left <= SPARE_DAYS + 2:
        return 1.0, even, [("time", 1)]
    speed, why = 1.0, []
    if lean:
        speed *= {2: 2.0, 1: 1.5, -1: 0.6, -2: 0.3}[int(max(-2, min(2, lean)))]
        why.append(("signals", 1 if lean > 0 else -1))
    if place is not None and place <= 0.25:
        speed = max(speed, 0.5) * 1.5
        why.append(("low", 1))
    if margin is not None and 0 < margin < 0.5:
        speed = max(speed, 0.5) * 1.5
        why.append(("margin", 1))
    if weeks <= 3 and speed < 1.0:                 # too close to the date to gamble on lower prices
        speed = 1.0
        why.append(("time", 1))
    return min(1.0, even * speed), even, why


def touch_chance(distance, sigma, days):
    """Chance that the price touches a level ``distance`` (log) away within ``days``, with no direction assumed."""
    if sigma <= 0 or days <= 0:
        return None
    return min(1.0, math.erfc(abs(distance) / (sigma * math.sqrt(days)) / math.sqrt(2)))


def plan_note(date, why=""):
    return f"Pricing plan {date.isoformat()}: {why}"


def is_plan_note(text):
    """Targets saved from a plan carry this note, so a new plan replaces only the old plan."""
    return bool(re.match(r"Pricing plan \d{4}-\d\d-\d\d: ", str(text or "")))


def in_ten(p):
    """'about 6 in 10'."""
    if p is None:
        return ""
    n = round(p * 10)
    return "less than 1 in 10" if n < 1 else "more than 9 in 10" if n > 9 else f"about {n} in 10"


def tick(base, price):
    step = 0.1 if base == "SBM" else 0.25
    return round(round(price / step) * step, 2)


# ── one contract ─────────────────────────────────────────────────────────
def advise(item, board, today):
    """``item``: {id, ref, base, month, mt, price, matched, quote_date, factor, fx, date, kind, spread, next_month,
    breakeven, saving, priced_week, events}. ``board``: {bias, score, max_score, signals, reliability, view}."""
    base, mt = item["base"], float(item["mt"])
    price, view = item.get("price"), board.get("view")
    out = dict(item, week_mt=0.0, limits=[], why=[], warnings=[], chance_basis="")
    out["days"] = trading_days_left(today, item["date"]) if item.get("date") else None
    if not item.get("date"):
        out.update(action="month", title="Enter the contract month", when="The pricing date is unknown until the CBOT month is on the contract.")
        return out
    if item["date"] <= today or out["days"] <= 2:
        late = item["date"] <= today
        out.update(action="urgent", title="Price or roll today", week_mt=mt,
                   when="The pricing date has been reached." if late else f"Only {out['days']} trading day{'s' if out['days'] != 1 else ''} left.")
        out["why"] = [(1, "There is no time left to wait for a better price.")]
        return _finish(out, item, today)
    if not price:
        out.update(action="noprice", title="No CBOT price", when="Update the quotes to get a plan.")
        return out

    # signals: used only when enough of them are fresh
    score, top = float(board.get("score") or 0), float(board.get("max_score") or 1) or 1.0
    lean, track = 0, board.get("track") or {}
    if board.get("bias") in ("UP", "DOWN"):
        if track.get("tested", 0) >= 20 and track["hits"] / track["tested"] < 0.5:
            out["warnings"].append(f"The recorded signals were right only {track['hits']} of {track['tested']} times, so they do not change the pace.")
        elif (board.get("reliability") if board.get("reliability") is not None else 100) < 50:
            out["warnings"].append("Most of the market signals are old or missing, so they do not change the pace.")
        else:
            lean = (2 if abs(score) / top >= 0.5 and len(board.get("signals") or []) >= 4 else 1) * (1 if board["bias"] == "UP" else -1)
    sigma = view["sigma"] if view else 0.0
    ahead = max(1, min(LOOK_AHEAD, out["days"] - SPARE_DAYS))
    normal = sigma * math.sqrt(ahead)
    be = item.get("breakeven")
    margin = math.log(be / price) / normal if be and be > 0 and normal > 0 else None
    share, even, reasons = pace(out["days"], lean, view["place"] if view else None, margin)
    out.update(share=share, even=even, weeks=round(1 / even), lean=lean)

    lot = LOT_MT.get(base, 500.0)
    want = mt * share
    done = min(float(item.get("priced_week") or 0.0), want)
    lots = math.floor((want - done) / lot + 0.5)
    week = mt if share >= 0.999 or mt <= lot * 1.25 and share >= 0.5 else min(mt, lots * lot)
    if mt - week < lot * 0.5 and week:
        week = mt
    out["week_mt"] = week

    texts = {("signals", 1): "Market signals lean to higher prices, so pricing earlier is safer.",
             ("signals", -1): "Market signals lean to lower prices, so there is less hurry.",
             ("low", 1): "The price is in the lowest quarter of its last six months.",
             ("margin", 1): "The import is cheaper than local by only a small margin. A normal price rise could remove it.",
             ("time", 1): "The pricing date is close, so waiting for lower prices is risky."}
    out["why"] = [(tone, texts[k, tone]) for k, tone in reasons]
    if view and view["place"] >= 0.75:
        out["why"].append((0, "The price is in the highest quarter of its last six months. This alone does not mean it will fall."))
    out["why"].append((0, f"Even pace: {out['weeks']} week{'s' if out['weeks'] != 1 else ''} left, so about {even * mt:,.0f} MT a week."))
    if be and be <= price:
        out["why"].append((0, f"At today's price the import costs more than local. It breaks even at CBOT {be:,.2f}."))
    if week >= mt:
        out.update(action="all", title=f"Price all {mt:,.0f} MT this week")
    elif week > 0:
        out.update(action="part", title=f"Price about {week:,.0f} MT this week")
    elif done and want - done < lot * 0.5:
        out.update(action="wait", title="Done for this week")
    else:
        out.update(action="wait", title="Wait this week")

    rest = mt - week
    if rest > 0.5 and normal > 0:
        half = round(rest / 2)
        up = price * math.exp(CAP * normal)
        cap, cap_why = up, "Limits the damage if the market rises."
        if be and price < be < up:
            cap, cap_why = be, "Above this level the import costs more than local."
        for level, q, kind, why in ((price * math.exp(-MID * normal), half, "BUY_BELOW", "A normal dip."),
                                    (price * math.exp(-LOW * normal), rest - half, "BUY_BELOW", "A large dip."),
                                    (cap, rest, "PROTECT_ABOVE", cap_why)):
            level = tick(base, level)
            out["limits"].append({"level": level, "qty_mt": q, "direction": kind, "why": why, "usd": level * item["factor"],
                                  "chance": touch_chance(math.log(level / price), sigma, ahead)})
        out["ahead"] = ahead
    return _finish(out, item, today)


def main_reason(row):
    """The reason that explains the action: to price sooner when it says price, to be patient when it says wait."""
    want = 1 if row["week_mt"] > 0 else -1
    texts = [t for tone, t in row["why"] if tone == want] or [t for _tone, t in row["why"] if t.startswith("Even pace")]
    return texts[0] if texts else ""


def _finish(out, item, today):
    """The 'when' sentence, the roll note and the data warnings."""
    review = today + dt.timedelta(days=7 - today.weekday())
    while not is_business_day(review):
        review += dt.timedelta(days=1)
    out["review"] = review
    ev = next((e for e in item.get("events") or [] if e["impact"] == "High" and today <= e["date"] <= item["date"]), None)
    name = EVENTS.get(ev["name"], (ev["name"],))[0] if ev else ""
    soon = bool(ev) and (ev["date"] - today).days <= 7
    if out["action"] in ("all", "part"):
        end = today + dt.timedelta(days=(4 - today.weekday()) % 7)
        while not is_business_day(end) and end > today:
            end -= dt.timedelta(days=1)
        when = f"By {date_text(end, today)}."
        if soon and out.get("lean", 0) >= 0:
            when = f"Before {date_text(ev['date'], today)}, when this report comes out: {name}."
        elif soon:
            when = f"By {date_text(end, today)}. A big report comes out on {date_text(ev['date'], today)}, so keep a maximum price in place."
        out["when"] = when
    elif out["action"] == "wait":
        lim = out["limits"]
        out["when"] = (f"Price half if CBOT falls to {lim[0]['level']:,.2f} and the rest at {lim[1]['level']:,.2f}. "
                       f"Price all of it if CBOT rises to {lim[2]['level']:,.2f}. " if lim else "") + \
            f"Otherwise look again on {date_text(review, today)}."
        if soon:
            out["when"] += f" Big report on {date_text(ev['date'], today)}: {name}."
    out["report"] = ev
    if item.get("spread") is not None and item.get("next_month"):
        usd = item["spread"] * item["factor"]
        out["roll"] = (f"Rolling to {item['next_month']} would cost about ${abs(usd):,.1f} per tonne more" if usd > 0 else
                       f"Rolling to {item['next_month']} would cost about ${abs(usd):,.1f} per tonne less") + ", before any supplier fee."
    if item.get("price") and not item.get("matched", True):
        out["warnings"].append("This contract's own CBOT month has no price, so the nearest month is used.")
    q = item.get("quote_date")
    if item.get("price") and (not q or (today - q).days > 4):
        out["warnings"].append("The CBOT price is old. Update the quotes before you act.")
    if item.get("breakeven") is None:
        out["warnings"].append("There is no break-even, because a local price, a premium or an exchange rate is missing.")
    elif item.get("local_date") and (today - item["local_date"]).days > 14:
        out["warnings"].append("The local price is older than two weeks, so the break-even may be out of date.")
    if item.get("kind") != "Deadline":
        out["warnings"].append("The pricing date is estimated. Enter the supplier's real deadline.")
    out["reason"] = main_reason(out)
    return out


def breakeven(at_price, at_other, price, other):
    """CBOT level where the saving against local is zero, from the saving at two prices (the relation is a line)."""
    if at_price is None or at_other is None or price == other:
        return None
    slope = (at_other - at_price) / (other - price)
    if not slope:
        return None
    level = price - at_price / slope
    return level if level > 0 else None


# ── does it work? ────────────────────────────────────────────────────────
def replay(closes, window=40, start_every=10):
    """Price-based part of the rule against pricing evenly, on past prices: every ``start_every`` trading days a
    contract with ``window`` days left is priced week by week both ways. {windows, saving_pct, better, clear}."""
    rets = returns(closes)
    index = level_index(rets)
    gains = []
    for t in range(200, len(index) - window, start_every):
        open_mt, paid, weeks, even_paid = 1.0, 0.0, 0, 0.0
        for k in range(0, window - SPARE_DAYS, 5):
            i = t + k
            v = price_view(index[max(0, i - 199):i + 1], rets[max(0, i - 199):i])
            share = pace(window - k, v["trend"], v["place"])[0] if v else 1.0
            if k + 5 >= window - SPARE_DAYS:
                share = 1.0
            paid += open_mt * share * index[i]
            open_mt -= open_mt * share
            even_paid += index[i]
            weeks += 1
        gains.append((even_paid / weeks - paid) / (even_paid / weeks) * 100)
    n = len(gains)
    if n < 10:
        return None
    mean = sum(gains) / n
    sd = math.sqrt(sum((g - mean) ** 2 for g in gains) / (n - 1))
    separate = max(2.0, n * start_every / window)           # overlapping windows count once
    return {"windows": n, "saving_pct": mean, "better": sum(g > 0 for g in gains) / n, "separate": round(separate),
            "clear": sd > 0 and abs(mean) / (sd / math.sqrt(separate)) >= 2, "from": closes[200][0], "to": closes[-1][0]}


def replay_text(r, usd=None):
    if not r:
        return "There are not enough saved prices yet to test this method on the past."
    size = f"{abs(r['saving_pct']):.1f}%" + (f" (about ${abs(r['saving_pct']) / 100 * usd:,.1f} per tonne)" if usd else "")
    word = "less" if r["saving_pct"] >= 0 else "more"
    head = f"Tested on {r['windows']} past periods ({r['separate']} that do not overlap), the price-based part of this method paid {size} {word} than pricing evenly."
    tail = (" The difference is larger than chance would normally give." if r["clear"] and r["saving_pct"] > 0 else
            " It did worse than pricing evenly, so treat its timing with care." if r["clear"] else
            " That is too small to be sure it was not chance.")
    return head + tail
