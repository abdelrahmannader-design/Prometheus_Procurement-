"""Market Brief: the Market desk and Market Signals in plain words, as a short PDF.

``compose(model)`` turns the numbers into sentences (no Tk, no network, no reportlab); ``write_pdf`` draws them.
The app supplies the model, so the brief can never disagree with the screen. Nothing here is a price forecast:
the direction is the app's existing weighted signal score, said in words.
"""
from __future__ import annotations

import datetime as dt

NAMES = {"CORN": "Corn", "SOYBEAN": "Soybeans", "SBM": "Soybean meal", "WHEAT": "Wheat"}
SOURCE_NAMES = {
    "cot": "Fund activity (CFTC)", "curve": "CBOT prices by month", "trend": "CBOT price history", "season": "Seasonal pattern",
    "wasde": "USDA monthly report, US", "weeks": "US crop health", "progress": "US planting and harvest", "yield": "US yield estimate",
    "stocks": "US grain in storage", "wasde_dates": "USDA report dates", "calendar": "US crop report calendar",
    "balances": "USDA monthly report, world", "conab": "Brazil crop (CONAB)", "argentina": "Argentina crop (SAGyP)",
    "weather": "US weather outlook (NOAA)", "oil": "US soybean crushing", "drought": "US drought map", "outlook": "US soybean outlook",
    "sales_CORN": "US export sales, corn", "sales_SOYBEAN": "US export sales, soybeans", "sales_SBM": "US export sales, soybean meal",
    "sales_WHEAT": "US export sales, wheat"}

QUESTIONS = {
    "Fund positioning (CFTC)": "What investment funds are doing",
    "US crop condition (USDA)": "Health of the US crop",
    "Crop progress (USDA)": "Planting and harvest pace in the US",
    "Yield forecast (USDA)": "Size of the US harvest",
    "Grain stocks (USDA)": "Grain in US storage",
    "Supply & demand (WASDE)": "Supply against demand",
    "Futures curve": "Prices for later delivery",
    "Price trend": "Recent price direction",
    "Seasonality (own history)": "What usually happens at this time of year",
}
# (signal, direction) → one sentence a non-trader can read. Missing pairs fall back to the signal's own reason.
REASONS = {
    ("US crop condition (USDA)", 1): "The crop is getting worse, so the harvest may be smaller.",
    ("US crop condition (USDA)", -1): "The crop is in better shape, so the harvest may be larger.",
    ("Crop progress (USDA)", 1): "Field work is behind its normal pace, which puts part of the crop at risk.",
    ("Crop progress (USDA)", -1): "Field work is ahead of its normal pace, which lowers the risk to the crop.",
    ("Yield forecast (USDA)", 1): "USDA lowered its harvest estimate. Less grain supports prices.",
    ("Yield forecast (USDA)", -1): "USDA raised its harvest estimate. More grain weighs on prices.",
    ("Grain stocks (USDA)", 1): "There is less grain in US storage than a year ago.",
    ("Grain stocks (USDA)", -1): "There is more grain in US storage than a year ago.",
    ("Supply & demand (WASDE)", 1): "USDA now expects less grain left over at the end of the season.",
    ("Supply & demand (WASDE)", -1): "USDA now expects more grain left over at the end of the season.",
    ("Futures curve", 1): "Buyers pay more for quick delivery than for later months. That is a sign of short supply today.",
    ("Futures curve", -1): "Later months cost clearly more than today. That is a sign of comfortable supply.",
    ("Price trend", 1): "The price is above its average of the last 50 and 200 trading days.",
    ("Price trend", -1): "The price is below its average of the last 50 and 200 trading days.",
    ("Seasonality (own history)", 1): "In past years prices usually rose in the coming month.",
    ("Seasonality (own history)", -1): "In past years prices usually fell in the coming month.",
}
# Fund activity has two different causes per direction, told apart by the signal's own reason.
FUNDS = {
    (1, True): "Funds hold very large bets on lower prices. To close them they have to buy, and prices can climb quickly.",
    (1, False): "Funds bought heavily last week, which supports prices for now.",
    (-1, True): "Funds hold very large bets on higher prices. If they start to sell, prices can drop quickly.",
    (-1, False): "Funds sold heavily last week, which weighs on prices for now.",
}
EVENTS = {
    "WASDE": ("USDA monthly supply report (WASDE)", "Prices often jump on this day."),
    "Grain Stocks": ("US grain in storage", "Shows how much grain is really left in the US."),
    "Crop Production Annual Summary": ("Final size of the US harvest", "USDA's last word on this year's crop."),
    "Crop Production": ("US harvest estimate", "A new estimate of the US crop."),
    "Prospective Plantings": ("US planting plans", "How much land US farmers plan to plant."),
    "Acreage": ("US planted area", "How much land US farmers really planted."),
    "Fats and Oils": ("US soybean crushing", "More crushing means more soybean meal."),
    "Small Grains": ("US wheat harvest summary", "Final size of the US wheat crop."),
}
WORDS = [
    ("CBOT", "The Chicago exchange that sets the world price of corn, soybeans, soybean meal and wheat."),
    ("Still to price", "Tonnes we have bought but whose CBOT price is not fixed yet. Their cost moves with the market."),
    ("Pricing date", "The last day to fix the price. An estimated date is first notice day, when that CBOT month starts "
                     "to expire. Check the real deadline with the supplier and enter it in Market desk, Portfolio."),
    ("Equal to local", "The CBOT price at which the import costs the same as buying local. Below it, the import is cheaper."),
    ("Contract month", "The delivery month of the CBOT contract, for example MAR-27. Each month has its own price."),
    ("Signals", "Nine public indicators such as crop reports, fund activity and price trend. Each one votes up, down or "
                "neutral and the stronger side gives the direction. It is a guide and not a forecast."),
    ("Days of supply", "How long the stock left at the end of the season would last at the normal rate of use. "
                       "Fewer days means a tighter market and more risk of higher prices."),
    ("WASDE", "USDA's monthly report on world production, use and stocks. It comes out around the 10th to 12th."),
]


# ── small wording helpers ────────────────────────────────────────────────
def _num(v):
    try:
        return None if v is None or v != v else float(v)
    except (TypeError, ValueError):
        return None


def tonnes(v):
    return f"{v or 0:,.0f} MT"


def million(v):
    """Million tonnes → words."""
    return f"{v:,.1f} million tonnes"


def money(v, currency="EGP"):
    v = abs(_num(v) or 0.0)
    if v >= 999_500:
        return f"{currency} {v / 1e6:,.1f} million"
    return f"{currency} {round(v, -3):,.0f}" if v >= 10_000 else f"{currency} {v:,.0f}"


def date_text(d, today=None):
    d = _day(d)
    if not d:
        return "unknown date"
    return f"{d.day} {d:%B}" + ("" if today and d.year == today.year else f" {d.year}")


def wait_text(days):
    if days is None:
        return "no date"
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days" if days > 0 else f"{-days} days ago" if days < -1 else "yesterday"


def _day(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


# ── reading the model ────────────────────────────────────────────────────
def verdict(board):
    """(direction −1/0/+1, strength word, short label, sentence)."""
    bias, score = board.get("bias"), abs(_num(board.get("score")) or 0.0)
    top = _num(board.get("max_score")) or 1.0
    name = NAMES.get(board["base"], board["base"])
    if not board.get("signals"):
        return 0, "none", "Not enough data", f"{name}: there is not enough data yet to give a direction."
    if bias not in ("UP", "DOWN"):
        return 0, "none", "No clear direction", f"{name}: the signals show no clear direction."
    d = 1 if bias == "UP" else -1
    strong = score / top >= 0.5 and len(board["signals"]) >= 4
    word = "higher" if d > 0 else "lower"
    return (d, "clear" if strong else "slight", f"Leaning {word}" if not strong else f"Pointing {word}",
            f"{name}: the signals {'point clearly' if strong else 'lean'} to {word} prices.")


def move(board, sessions):
    """Price change over the last ``sessions`` saved closes: {pct, usd, rolled} or None."""
    rows = [r for r in board.get("closes") or [] if _num(r[1])]
    now = _num(board.get("price"))
    if now is None or len(rows) < sessions + 1:
        return None
    qd = _day(board.get("quote_date"))
    if qd and rows[-1][0] >= qd:                      # the quote is from the same session as the last close
        rows = [r for r in rows if r[0] < qd]
    if len(rows) < sessions:
        return None
    old = rows[-sessions]
    return {"pct": (now / old[1] - 1) * 100, "usd": (now - old[1]) * (_num(board.get("factor")) or 0.0),
            "rolled": len(old) > 2 and bool(board.get("contract")) and str(old[2]).upper()[:6] != str(board["contract"]).upper()[:6]}


def cost(board, sign=1):
    """'EGP 12.3 million' for a 10% move on the unpriced tonnes; USD when there is no usable EGP figure."""
    if board.get("up10_egp") and board.get("egp_complete", True):
        return money(board["up10_egp"] * sign)
    return money((board.get("up10_usd") or 0.0) * sign, "USD") if board.get("up10_usd") else "—"


def supply(board):
    """Days of supply now and in the previous report, for the US and the world."""
    b = board.get("balance")
    if not b:
        return None
    out = {"year": b.get("year"), "date": b.get("date"), "previous": b.get("previous"), "areas": []}
    for area, label in (("US", "United States"), ("World", "World")):
        now, old = _num((b["now"].get(area) or {}).get("ratio")), _num((b["prior"].get(area) or {}).get("ratio"))
        if now is not None and old is not None:
            out["areas"].append({"label": label, "now": now * 3.65, "prior": old * 3.65, "change": (now - old) * 3.65})
    return out if out["areas"] else None


def supply_word(s):
    total = sum(a["change"] for a in s["areas"])
    return "more" if total >= 0.5 else "less" if total <= -0.5 else "about the same"


def supply_text(s, base):
    word = supply_word(s)
    what = "soybeans, the raw material of meal," if base == "SBM" else ""
    parts = [f"{a['now']:.0f} days of supply in the {'US' if a['label'] == 'United States' else 'world'} ({a['prior']:.0f} before)" for a in s["areas"]]
    end = {"more": "More stock usually holds prices down.", "less": "Less stock usually supports prices.",
           "about the same": "This is neutral for prices."}[word]
    amount = f"{word} stock" + (f" of {what}" if what else "") if word != "about the same" else "about the same stock" + (f" of {what}" if what else "")
    return f"USDA expects {amount} at the end of the season: {_join(parts)}. {end}"


def news(board, model):
    """Supply and demand facts as (tone, sentence). tone: +1 supports prices, −1 weighs on them, 0 neutral."""
    out, base, today = [], board["base"], model["today"]
    crop = "SOYBEAN" if base == "SBM" else base
    label = "soybean" if crop == "SOYBEAN" else NAMES[crop].lower()
    weeks = (board.get("sales") or {}).get("weeks") or []
    if len(weeks) >= 3 and (today - _day(weeks[0]["date"])).days <= 21:
        net = weeks[0]["net"]
        avg = sum(w["net"] for w in weeks[1:]) / len(weeks[1:])
        when = date_text(weeks[0]["date"], today)
        if avg > 0:
            pct = (net / avg - 1) * 100
            tone = 1 if pct >= 15 else -1 if pct <= -15 else 0
            how = ("in line with recent weeks" if not tone else f"{min(abs(pct), 999):.0f}% {'more' if pct > 0 else 'less'} than the average of recent weeks")
            tail = (" Strong demand supports prices." if tone > 0 else " Weak demand weighs on prices." if tone < 0 else "")
            out.append((tone, (f"US exporters sold {net:,.0f} tonnes in the week to {when}, {how}." if net >= 0 else
                               f"US buyers abroad cancelled more than they bought in the week to {when}.") + tail))
    br = (model.get("brazil") or {})
    pair = (br.get("boards") or {}).get(crop)
    if pair and pair[0]:
        pct = (pair[1] / pair[0] - 1) * 100
        tone = -1 if pct >= 2 else 1 if pct <= -2 else 0
        out.append((tone, f"Brazil expects a {label} crop of {million(pair[1])}, " +
                    ("about the same as last season." if not tone else
                     f"{abs(pct):.0f}% {'larger' if pct > 0 else 'smaller'} than last season. "
                     + ("More supply weighs on prices." if tone < 0 else "Less supply supports prices."))))
    ar = ((model.get("argentina") or {}).get("boards") or {}).get(crop)
    ad = _day((model.get("argentina") or {}).get("date"))
    if ar and ad and (today - ad).days <= 21:
        out.append((0, f"Argentina has {'planted' if ar['stage'] == 'Planting' else 'harvested'} {ar['latest']:.0f}% of its "
                       f"{label} area, up from {ar['prior']:.0f}% a week earlier (report of {date_text(ad, today)})."))
    wx = weather(base, model)
    if wx:
        out.append(wx)
    return out


def weather(base, model):
    today, data = model["today"], model.get("weather") or {}
    states = ("Kansas", "Nebraska") if base == "WHEAT" else ("Iowa", "Illinois", "Nebraska", "Minnesota")
    if base != "WHEAT" and not 4 <= today.month <= 9:
        return 0, "US corn and soybean fields are empty in winter. US weather starts to matter again from April."
    d = _day(data.get("date"))
    if not d or (today - d).days > 4 or not data.get("periods"):
        return None
    p = data["periods"][-1]
    dry = [s for s in states if (p["states"].get(s) or "NN")[1] == "B"]
    wet = [s for s in states if (p["states"].get(s) or "NN")[1] == "A"]
    when = p["dates"]
    if len(dry) > len(states) / 2:
        return 1, f"Drier than normal weather is expected in {_join(dry)} ({when}). Dry fields can hurt the crop and support prices."
    if len(wet) > len(states) / 2:
        return -1, f"Wetter than normal weather is expected in {_join(wet)} ({when}). Moisture usually helps the crop."
    return 0, f"No unusual rain or dryness is expected in the main US growing states ({when})."


def step(board, model):
    """One suggested next step. Rules only: deadline first, then the direction of the signals."""
    mt, d = board.get("unpriced") or 0.0, verdict(board)[0]
    if mt <= 0.5:
        return "No action needed."
    plans = [r for r in model.get("contracts") or [] if r["base"] == board["base"]]
    if plans:
        urgent = sum(r["week_mt"] for r in plans if r["action"] == "urgent")
        week = sum(r["week_mt"] for r in plans if r["action"] in ("all", "part"))
        parts = ([f"Urgent: price or roll {tonnes(urgent)} today."] if urgent else []) + ([f"Price about {tonnes(week)} this week."] if week else [])
        return " ".join(parts or ["Wait this week." if any(r["action"] == "wait" for r in plans) else "Some data is missing."]) + " See the contract plan."
    dl = next((r for r in model.get("deadlines") or [] if r["base"] == board["base"]), None)
    if dl and dl["days"] is not None and dl["days"] <= 0:
        return f"Urgent: the date for {tonnes(dl['mt'])} ({dl['month']}) has been reached. Price it or roll it now."
    if dl and dl["days"] is not None and dl["days"] <= 14:
        return f"Decide now on {tonnes(dl['mt'])} ({dl['month']}). Only {dl['days']} days left."
    if d > 0:
        return "Consider pricing part of it now and set a maximum price for the rest."
    if d < 0:
        return "No rush to price everything. Set a target price to buy at, and a maximum price in case the market turns."
    return "Price it in steps instead of all at once, and set a maximum price."


def dates(model, limit=7):
    """Pricing dates and market-moving reports in one list, soonest first."""
    today, rows = model["today"], []
    groups = {}
    for r in model.get("deadlines") or []:
        if r["date"] is None:
            continue
        g = groups.setdefault((r["date"], r["base"], r["month"], r["kind"]), [0.0, 0])
        g[0] += r["mt"]; g[1] += 1
    for (d, base, mon, kind), (mt, n) in groups.items():
        rows.append({"date": d, "kind": "price", "title": f"Price {tonnes(mt)} of {NAMES.get(base, base).lower()} ({mon})",
                     "why": (f"{n} contract{'s' if n > 1 else ''}, " + ("agreed deadline." if kind == "Deadline" else
                             "estimated date.")),
                     "estimated": kind != "Deadline"})
    by_day = {}
    for e in model.get("events") or []:
        if e.get("custom") or e["name"] in EVENTS and (e.get("impact") == "High" or e["name"] == "Fats and Oils"):
            by_day.setdefault(e["date"], []).append(e)
    for d, evs in by_day.items():
        evs = sorted(evs, key=lambda e: (e["name"] != "WASDE", e["name"]))
        names = [EVENTS.get(e["name"], (e["name"], ""))[0] for e in evs]
        rows.append({"date": d, "kind": "report", "title": names[0] + (f" and {len(names) - 1} more" if len(names) > 1 else ""),
                     "why": EVENTS.get(evs[0]["name"], ("", evs[0].get("detail") or ""))[1],
                     "major": any(e.get("impact") == "High" for e in evs), "estimated": any(e.get("estimated") for e in evs)})
    rows.sort(key=lambda r: (r["date"], r["kind"] != "price"))
    past = [r for r in rows if r["date"] < today and r["kind"] == "price"]
    out = (past + [r for r in rows if r["date"] >= today])[:limit]
    for r in out:
        r["days"] = (r["date"] - today).days
    return out


# ── memory between briefs ────────────────────────────────────────────────
def facts(model):
    """What the next brief needs to say what changed. Small and JSON-safe."""
    out = {"date": model["today"].isoformat(), "at": model.get("generated") or "", "fx": _num((model.get("fx") or {}).get("rate")), "boards": {}}
    for b in model["boards"]:
        s = supply(b)
        out["boards"][b["base"]] = {"direction": verdict(b)[0], "price": _num(b.get("price")), "contract": b.get("contract") or "",
                                    "unpriced": round(b.get("unpriced") or 0.0, 1), "wasde": (b.get("balance") or {}).get("date") or "",
                                    "days": [round(a["now"], 1) for a in s["areas"]] if s else []}
    out["contracts"] = {r["id"]: {"ref": r["ref"], "action": r["action"], "title": r["title"]} for r in model.get("contracts") or []}
    return out


def changes(prev, model):
    """Sentences about what is different from the previous brief."""
    if not prev or not prev.get("boards"):
        return None
    now, out = facts(model), []
    word = {1: "higher prices", -1: "lower prices", 0: "no clear direction"}
    for b in model["boards"]:
        base, name = b["base"], NAMES[b["base"]]
        a, z = prev["boards"].get(base), now["boards"][base]
        if not a:
            continue
        if a["direction"] != z["direction"]:
            out.append((z["direction"], f"{name}: the signals moved from {word[a['direction']]} to {word[z['direction']]}."))
        if a.get("price") and z["price"] and a.get("contract") == z["contract"]:
            pct = (z["price"] / a["price"] - 1) * 100
            if abs(pct) >= 1:
                out.append((1 if pct > 0 else -1, f"{name}: the CBOT price {'rose' if pct > 0 else 'fell'} {abs(pct):.1f}%."))
        if z["wasde"] and a.get("wasde") and z["wasde"] > a["wasde"]:
            s = supply(b)
            out.append((0, f"{name}: a new USDA supply report came out on {date_text(z['wasde'], model['today'])}."
                           + (f" It shows {supply_word(s)} stock at the end of the season." if s else "")))
        diff = z["unpriced"] - (a.get("unpriced") or 0.0)
        if abs(diff) >= 1:
            out.append((0, f"{name}: {tonnes(abs(diff))} " + ("less" if diff < 0 else "more") + f" to price than before (now {tonnes(z['unpriced'])})."))
    order = {"urgent": 0, "all": 1, "part": 2, "wait": 3}
    moved = [(order.get(z["action"], 4), z) for i, z in now["contracts"].items()
             if (prev.get("contracts") or {}).get(i) and prev["contracts"][i]["action"] != z["action"]]
    moved.sort(key=lambda x: (x[0], x[1]["ref"]))
    out += [(0, f"{z['ref']}: the plan is now \"{z['title']}\".") for _o, z in moved[:3]]
    if len(moved) > 3:
        out.append((0, f"The plan also changed for {len(moved) - 3} more contract{'s' if len(moved) > 4 else ''}."))
    if prev.get("fx") and now["fx"]:
        pct = (now["fx"] / prev["fx"] - 1) * 100
        if abs(pct) >= 0.5:
            out.append((1 if pct > 0 else -1, f"The dollar {'rose' if pct > 0 else 'fell'} {abs(pct):.1f}% to {now['fx']:.2f} EGP."))
    return out


# ── the whole brief as text ──────────────────────────────────────────────
def headline(model):
    today, lines = model["today"], []
    boards = sorted(model["boards"], key=lambda b: -(b.get("unpriced") or 0))
    held = [b for b in boards if (b.get("unpriced") or 0) > 0.5]
    if held:
        total = sum(b["unpriced"] for b in held)
        lines.append(f"We still have to fix the price of {tonnes(total)}: "
                     + _join(f"{tonnes(b['unpriced'])} of {NAMES[b['base']].lower()}" for b in held) + ".")
        usd = sum(b.get("up10_usd") or 0 for b in held)
        egp = sum(b.get("up10_egp") or 0 for b in held)
        full = all(b.get("egp_complete", True) for b in held)
        if usd:
            lines.append(f"If CBOT prices rise 10%, this costs us about {money(egp) if egp and full else money(usd, 'USD')} more. "
                         "If they fall 10%, we save the same amount.")
    else:
        lines.append("All open tonnes are priced. A move in CBOT prices does not change our cost today.")
    ups = [b for b in held or boards if verdict(b)[0] > 0]
    downs = [b for b in held or boards if verdict(b)[0] < 0]
    rest = [b for b in held or boards if verdict(b)[0] == 0]
    said = []
    if ups:
        said.append(f"higher prices for {_join(NAMES[b['base']].lower() for b in ups)}")
    if downs:
        said.append(f"lower prices for {_join(NAMES[b['base']].lower() for b in downs)}")
    if said:
        lines.append("The signals lean to " + " and to ".join(said) + "."
                     + (f" There is no clear direction for {_join(NAMES[b['base']].lower() for b in rest)}." if rest else ""))
    else:
        lines.append("The signals show no clear direction" + (" for what we still have to price." if held else "."))
    todo = [r for r in model.get("contracts") or [] if r["week_mt"] > 0]
    if todo:
        lines.append(f"This week's plan: price about {tonnes(sum(r['week_mt'] for r in todo))} on {len(todo)} contract{'s' if len(todo) > 1 else ''}. "
                     "The next page shows each one.")
    elif held and model.get("contracts"):
        lines.append("This week's plan: wait, unless CBOT reaches one of the limits on the next page.")
    coming = dates(model, 40)
    price = next((r for r in coming if r["kind"] == "price"), None)
    if price:
        if price["days"] < 0:
            lines.append(f"Urgent: a pricing date has already passed. {price['title']}.")
        else:
            lines.append(f"The next pricing date is {date_text(price['date'], today)} ({wait_text(price['days'])}): "
                         f"{price['title'][0].lower() + price['title'][1:]}.")
    rep = next((r for r in coming if r["kind"] == "report" and r["major"] and r["days"] >= 0), None)
    if rep:
        lines.append(f"The next big report is on {date_text(rep['date'], today)} ({wait_text(rep['days'])}). Prices can jump that day.")
    return lines


def reasons(board):
    """Signals as {name, tone, text, detail, as_of}, strongest first; neutral ones apart."""
    voted, neutral = [], []
    for s in board.get("signals") or []:
        d = s.get("direction") or 0
        row = {"name": QUESTIONS.get(s["name"], s["name"]), "tone": d, "weight": _num(s.get("weight")) or 0.0,
               "text": (FUNDS.get((d, "biggest" in str(s.get("why")))) if s["name"].startswith("Fund positioning") else
                        REASONS.get((s["name"], d))) or s.get("why") or "", "detail": s.get("reading") or ""}
        (voted if d else neutral).append(row)
    voted.sort(key=lambda r: -r["weight"])
    return voted, neutral


def warnings(model):
    """Things that make the numbers less safe to use, in plain words."""
    out, today = [], model["today"]
    old = [s["title"] for s in model.get("sources") or [] if s.get("warn")]
    if old:
        out.append(f"{len(old)} of {len(model['sources'])} information sources could not be confirmed as current. "
                   "The last page shows the date of each one.")
    stale = [b for b in model["boards"] if (b.get("unpriced") or 0) > 0.5 and
             (not _day(b.get("quote_date")) or (today - _day(b["quote_date"])).days > 4)]
    if stale:
        out.append("The CBOT price is old for " + _join(NAMES[b["base"]].lower() for b in stale) + ". Check it before deciding.")
    if "contracts" in model and model["contracts"] is None:
        out.append("The plan for each contract could not be made. The error log has the reason.")
    nomonth = sum(r["mt"] for r in model.get("deadlines") or [] if r["date"] is None)
    if nomonth > 0.5:
        out.append(f"{tonnes(nomonth)} have no contract month entered, so their pricing date is unknown.")
    pf = model.get("portfolio") or {}
    if pf.get("proxy"):
        out.append(f"For {tonnes(pf['proxy'])} the exact contract month has no price, so the nearest month was used.")
    if pf.get("missing"):
        out.append(f"{tonnes(pf['missing'])} have no CBOT price and are not in the cost figures.")
    if pf.get("excluded"):
        out.append(f"{pf['excluded']} contract{'s are' if pf['excluded'] > 1 else ' is'} missing a cost or an exchange rate, so the EGP totals are incomplete.")
    fxd = _day((model.get("fx") or {}).get("date"))
    if not _num((model.get("fx") or {}).get("rate")):
        out.append("There is no USD/EGP rate saved, so amounts are in dollars.")
    elif not fxd or (today - fxd).days > 4:
        out.append("The USD/EGP rate has no recent date. Check it before using the EGP amounts.")
    return out


def compose(model, previous=None):
    boards = sorted(model["boards"], key=lambda b: -(b.get("unpriced") or 0))
    pages = []
    for b in boards:
        voted, neutral = reasons(b)
        s = supply(b)
        pages.append({"base": b["base"], "name": NAMES[b["base"]], "board": b, "verdict": verdict(b), "reasons": voted, "neutral": neutral,
                      "supply": s, "supply_text": supply_text(s, b["base"]) if s else "", "news": news(b, model), "step": step(b, model),
                      "week": move(b, 5), "month": move(b, 21)})
    return {"contracts": model.get("contracts") or [], "today": model["today"], "generated": model.get("generated") or "", "headline": headline(model), "pages": pages,
            "changes": changes(previous, model), "previous_date": (previous or {}).get("date"), "dates": dates(model),
            "warnings": warnings(model), "sources": model.get("sources") or [], "fx": model.get("fx") or {}}


# ── PDF ──────────────────────────────────────────────────────────────────
def write_pdf(brief, dest):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    H = colors.HexColor
    ink, soft, line = H("#16233A"), H("#5B6B82"), H("#D9E0EA")
    navy, panel = H("#12294B"), H("#F3F6FB")
    tone_ink = {1: H("#B4232F"), -1: H("#13764A"), 0: H("#5B6B82")}
    tone_bg = {1: H("#FBE9EA"), -1: H("#E4F4EC"), 0: H("#EBEFF5")}
    amber, amber_bg = H("#8A5300"), H("#FFF3DC")
    W, HT = A4
    L, R = 45.0, W - 45.0
    FLOOR = 50.0
    c = canvas.Canvas(dest, pagesize=A4)
    c.setTitle(f"Market Brief {brief['today'].isoformat()}")
    c.setAuthor("Prometheus Procurement")
    st = {"page": 0, "head": ("", "")}

    def tx(t):
        t = str(t)
        for a, b in (("—", "-"), ("–", "-"), ("’", "'"), ("−", "-"), ("…", "..."), ("≥", ">=")):
            t = t.replace(a, b)
        return " ".join("".join(ch if ord(ch) < 256 else " " for ch in t).split())

    def lines(text, width, font="Helvetica", size=10):
        out, cur = [], ""
        for w in tx(text).split():
            t = (cur + " " + w).strip()
            if cur and c.stringWidth(t, font, size) > width:
                out.append(cur); cur = w
            else:
                cur = t
        return out + [cur] if cur else out

    def put(x, y, t, size=10, bold=False, color=ink, right=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size); c.setFillColor(color)
        (c.drawRightString if right else c.drawString)(x, y, tx(t))

    def para(x, y, text, width, size=10, bold=False, color=ink, lead=None):
        """Draws from baseline y downwards; returns the next free baseline."""
        lead = lead or size * 1.38
        for ln in lines(text, width, "Helvetica-Bold" if bold else "Helvetica", size):
            put(x, y, ln, size, bold, color); y -= lead
        return y

    def tall(text, width, size=10, bold=False, lead=None):
        return len(lines(text, width, "Helvetica-Bold" if bold else "Helvetica", size)) * (lead or size * 1.38)

    def arrow(x, y, tone, s=4.2):
        c.setFillColor(tone_ink[tone])
        if not tone:
            c.rect(x - s, y - 1.2, 2 * s, 2.4, fill=1, stroke=0); return
        p = c.beginPath()
        p.moveTo(x - s, y - s * .75 * tone); p.lineTo(x + s, y - s * .75 * tone); p.lineTo(x, y + s * .95 * tone); p.close()
        c.drawPath(p, fill=1, stroke=0)

    def pill(x, y, label, tone, size=9):
        w = c.stringWidth(tx(label), "Helvetica-Bold", size) + 27
        c.setFillColor(tone_bg[tone]); c.roundRect(x, y - 5.5, w, 18, 9, fill=1, stroke=0)
        arrow(x + 12, y + 3.4, tone); put(x + 20, y, label, size, True, tone_ink[tone])
        return w

    def foot():
        c.setStrokeColor(line); c.setLineWidth(.6); c.line(L, 38, R, 38)
        put(L, 26, f"Prometheus Market Brief  |  made {brief['generated']}  |  A guide based on public data, not a price forecast.", 7.5, color=soft)
        put(R, 26, f"Page {st['page']}", 7.5, color=soft, right=True)

    def page(title, right="", sub=""):
        if st["page"]:
            foot(); c.showPage()
        st["page"] += 1; st["head"] = (title, right)
        c.setFillColor(navy); c.rect(0, HT - 74, W, 74, fill=1, stroke=0)
        put(L, HT - 38, title, 21, True, colors.white)
        if right:
            put(R, HT - 37, right, 10.5, True, colors.white, right=True)
        if sub:
            put(L, HT - 57, sub, 10, color=H("#C9D7EC"))
        return HT - 100

    def room(y, need):
        if y - need >= FLOOR:
            return y
        t, r = st["head"]
        return page(t if t.endswith("(continued)") else t + " (continued)", r)

    def section(y, title, need=60):
        y = room(y, need + 20)
        put(L, y, title, 12, True, navy)
        c.setStrokeColor(line); c.setLineWidth(.8); c.line(L, y - 6, R, y - 6)
        return y - 22

    def bullets(y, rows, size=10):
        for tone, text in rows:
            h = tall(text, R - L - 18, size)
            y = room(y, h)
            arrow(L + 5, y + size * .34, tone)
            y = para(L + 18, y, text, R - L - 18, size) - 3.5
        return y

    today = brief["today"]
    # ── page 1 ──
    y = page("Market Brief", f"{today:%A} {date_text(today)}", "What the market is doing, what it means for our contracts, and what to do next")
    inner = R - L - 28
    box = sum(tall(t, inner - 12, 10.5) + 4 for t in brief["headline"]) + 32
    c.setFillColor(panel); c.roundRect(L, y - box + 12, R - L, box, 7, fill=1, stroke=0)
    put(L + 14, y - 7, "In short", 12, True, navy)
    yy = y - 25
    for t in brief["headline"]:
        urgent = t.startswith("Urgent")
        c.setFillColor(tone_ink[1] if urgent else navy); c.circle(L + 17, yy + 3.4, 1.8, fill=1, stroke=0)
        yy = para(L + 26, yy, t, inner - 12, 10.5, urgent, tone_ink[1] if urgent else ink) - 4
    y = y - box - 8
    if brief["warnings"]:
        h = sum(tall(t, inner, 9) + 2 for t in brief["warnings"]) + 26
        c.setFillColor(amber_bg); c.roundRect(L, y - h + 12, R - L, h, 7, fill=1, stroke=0)
        put(L + 14, y - 4, "Check before you use the numbers", 9.5, True, amber)
        yy = y - 18
        for t in brief["warnings"]:
            yy = para(L + 14, yy, t, inner, 9, color=amber) - 2
        y = y - h - 10

    y = section(y, "Each commodity at a glance", 110)
    X = [L, L + 108, L + 222, L + 290, L + 368]
    for x, t in zip(X, ("Price now", "Direction", "Still to price", "If CBOT rises 10%", "Suggested step")):
        put(x, y + 2, t, 8.2, True, soft)
    y -= 13
    for p in brief["pages"]:
        b = p["board"]
        wide = R - X[4]
        h = max(38, tall(p["step"], wide, 8.8, lead=11.4) + 8)
        y = room(y, h)
        put(X[0], y - 3, p["name"], 11, True)
        if _num(b.get("price")):
            put(X[0], y - 16, f"${b['price'] * b['factor']:,.0f} per tonne" if b.get("factor") else "", 9)
            wk = p["week"]
            if wk and not wk["rolled"]:
                put(X[0], y - 27, f"{'up' if wk['pct'] > 0 else 'down'} {abs(wk['pct']):.1f}% this week" if abs(wk["pct"]) >= .05 else "unchanged this week", 8, color=soft)
        else:
            put(X[0], y - 16, "No price saved", 9, color=soft)
        pill(X[1], y - 5, p["verdict"][2] if p["verdict"][2] != "No clear direction" else "Unclear", p["verdict"][0], 8.6)
        mt = b.get("unpriced") or 0
        put(X[2], y - 4, f"{mt:,.0f}" if mt > .5 else "None", 10, mt > .5, ink if mt > .5 else soft)
        if mt > .5:
            put(X[2], y - 15, "tonnes", 8, color=soft)
            txt = cost(b).split(" ", 1)
            put(X[3], y - 4, ("+ " + " ".join(txt)) if len(txt) > 1 else txt[0], 9 if len(" ".join(txt)) < 15 else 7.8, True, tone_ink[1])
            put(X[3], y - 15, "extra cost", 8, color=soft)
        else:
            put(X[3], y - 4, "No effect", 9, color=soft)
        para(X[4], y - 3, p["step"], wide, 8.8, lead=11.4)
        y -= h
        c.setStrokeColor(line); c.setLineWidth(.5); c.line(L, y + 7, R, y + 7)
        y -= 4
    y -= 8

    if brief["changes"] is None:
        first = [(0, "This is the first brief. From the next one, this section lists what has changed.")]
    else:
        first = brief["changes"] or [(0, "Nothing important changed.")]
    y = section(y, "What changed since " + (date_text(brief["previous_date"], today) if brief["changes"] is not None else "last time"), 30)
    y = bullets(y, first[:7]) - 8

    y = section(y, "Dates to watch", 60)
    for r in brief["dates"]:
        why = r["why"] + (" Date is an estimate." if r["estimated"] and r["kind"] == "report" else "")
        x = L + 148
        used = c.stringWidth(tx(r["title"]), "Helvetica-Bold", 9.5) + 8
        inline = used + c.stringWidth(tx(why), "Helvetica", 8.5) <= R - x
        y = room(y, 15 if inline else 27)
        hot = r["kind"] == "price" and r["days"] <= 14
        put(L, y, f"{r['date'].day} {r['date']:%b %Y}", 9.5, True, tone_ink[1] if hot else ink)
        put(L + 76, y, wait_text(r["days"]), 9, color=tone_ink[1] if hot else soft)
        put(x, y, r["title"], 9.5, True)
        if inline:
            put(x + used, y, why, 8.5, color=soft); y -= 15
        else:
            y = para(x, y - 11.5, why, R - x, 8.5, color=soft) - 3.5
    if not brief["dates"]:
        y = para(L, y, "No pricing dates or major reports in the coming weeks.", R - L, 10, color=soft)

    # ── the plan of every contract ──
    if brief["contracts"]:
        y = page("When to price each contract", f"{len(brief['contracts'])} open", "A plan based on the pricing date, the market signals and our break-even. It is not a forecast.")
        tone_of = {"urgent": 1, "all": 1, "part": 1}
        for r in brief["contracts"]:
            facts = [f"{tonnes(r['mt'])} of {NAMES[r['base']].lower()} still open"]
            if r.get("date"):
                facts.append(f"{r['month']}, price by {date_text(r['date'], today)}" + (" (estimated)" if r.get("kind") != "Deadline" else ""))
            if r.get("price"):
                facts.append(f"CBOT now {r['price']:,.2f}")
            if r.get("breakeven"):
                facts.append(f"equal to local at {r['breakeven']:,.2f}")
            lim = r["limits"]
            limits = (f"For the rest: buy at {lim[0]['level']:,.2f} or {lim[1]['level']:,.2f} if CBOT falls. Price all of it if CBOT rises to {lim[-1]['level']:,.2f}." if lim and r["week_mt"] else "")
            why = r.get("reason") or ""
            texts = [(r["when"], 9.8, ink), (limits, 9.8, ink), (("Why: " + why) if why else "", 9, soft)]
            texts = [t for t in texts if t[0]]
            h = 34 + sum(tall(t, R - L, z) for t, z, _c in texts) + 12
            y = room(y, h)
            put(L, y, r["ref"], 11.5, True)
            hot = tone_of.get(r["action"], 0)
            w = c.stringWidth(tx(r["title"]), "Helvetica-Bold", 9.5) + 18
            c.setFillColor(tone_bg[1] if r["action"] == "urgent" else H("#E3ECFB") if hot else tone_bg[0])
            c.roundRect(R - w, y - 5.5, w, 18, 9, fill=1, stroke=0)
            put(R - w + 9, y, r["title"], 9.5, True, tone_ink[1] if r["action"] == "urgent" else navy if hot else soft)
            y = para(L, y - 15, "  |  ".join(facts), R - L, 8.8, color=soft) - 2
            for t, z, col in texts:
                y = para(L, y, t, R - L, z, color=col)
            c.setStrokeColor(line); c.setLineWidth(.5); c.line(L, y + 4, R, y + 4)
            y -= 12

    # ── one page per commodity ──
    for p in brief["pages"]:
        b, (d, _s, label, sentence) = p["board"], p["verdict"]
        price = f"${b['price'] * b['factor']:,.0f} per tonne" if _num(b.get("price")) and b.get("factor") else "No price"
        y = page(p["name"], price, (f"CBOT {b['price']:,.2f} {b['unit']}  |  {b.get('contract') or 'nearest month'}  |  price of {date_text(b.get('quote_date'), today)}"
                                    if _num(b.get("price")) else "No CBOT price saved yet"))
        used = pill(L, y - 2, label, d, 11)
        said = sentence.split(": ", 1)[1]
        y = para(L + used + 12, y - 2, said[0].upper() + said[1:], R - L - used - 12, 12, True) - 4
        rel = _num(b.get("reliability"))
        if b.get("signals") and rel is not None and rel < 50:
            y = para(L, y, "Only a small part of the data behind this is fresh, so treat it with care.", R - L, 9.5, color=amber)
        y -= 6
        # money box
        mt = b.get("unpriced") or 0
        body = (f"We still have to price {tonnes(mt)}" + (" (" + ", ".join(f"{tonnes(q)} on {m}" for m, q in b.get("months") or []) + ")" if b.get("months") else "")
                + f". A 10% rise would add about {cost(b)}. A 10% fall would save the same amount." if mt > .5
                else f"We have no {p['name'].lower()} waiting to be priced, so this market does not change our open contracts today.")
        h = tall(body, inner, 10) + tall(p["step"], inner - 88, 10, True) + 40
        c.setFillColor(panel); c.roundRect(L, y - h + 12, R - L, h, 7, fill=1, stroke=0)
        put(L + 14, y - 6, "What it means for us", 11, True, navy)
        yy = para(L + 14, y - 22, body, inner, 10) - 4
        put(L + 14, yy, "Suggested step:", 10, True, navy)
        para(L + 102, yy, p["step"], inner - 88, 10, True)
        y -= h + 12

        y = chart(c, b, p, L, R, y, put, section, para, room, dict(ink=ink, soft=soft, line=line, navy=navy, panel=panel), today)

        y = section(y, "Why: what pushes the price", 40)
        if p["reasons"]:
            for r in p["reasons"][:3]:
                h = 14 + tall(r["text"], R - L - 18, 9.8) + 4
                y = room(y, h)
                arrow(L + 5, y + 3.4, r["tone"], 4.8)
                put(L + 18, y, r["name"], 10, True)
                put(R, y, "pushes prices up" if r["tone"] > 0 else "pushes prices down", 8.5, True, tone_ink[r["tone"]], right=True)
                y = para(L + 18, y - 13.5, r["text"], R - L - 18, 9.8) - 4
            more = p["reasons"][3:]
            if more:
                y = room(y, 26)
                y = para(L, y, "Smaller effects: " + ", ".join(f"{r['name'][0].lower() + r['name'][1:] if not r['name'].startswith('US') else r['name']} ({'up' if r['tone'] > 0 else 'down'})" for r in more) + ".", R - L, 9, color=soft)
        else:
            y = para(L, y, "None of the signals pushes the price in one direction at the moment.", R - L, 10)
        if p["neutral"]:
            y = room(y, 26)
            y = para(L, y, "No clear effect right now: " + ", ".join(r["name"][0].lower() + r["name"][1:] if not r["name"].startswith("US") else r["name"] for r in p["neutral"]) + ".", R - L, 9, color=soft)
        y -= 8

        s = p["supply"]
        if s:
            y = section(y, "How much stock is there?", 100)
            top = max(max(a["now"], a["prior"]) for a in s["areas"]) or 1
            for a in s["areas"]:
                y = room(y, 31)
                put(L, y - 6, a["label"], 10, True)
                for k, (v, name, col) in enumerate(((a["now"], "now", navy), (a["prior"], "previous report", H("#AFC0D8")))):
                    w = 250 * v / top
                    c.setFillColor(col); c.roundRect(L + 92, y - 1 - k * 13, max(w, 2), 9, 2, fill=1, stroke=0)
                    put(L + 98 + w, y + .8 - k * 13, f"{v:.0f} days, {name}", 8.6, not k, ink if not k else soft)
                y -= 31
            y = para(L, y + 2, p["supply_text"], R - L, 10)
            y = para(L, y, f"USDA figures for the {s['year']} season, reports of {date_text(s['date'], today)} and {date_text(s['previous'], today)}.", R - L, 8.2, color=soft) - 8
        if p["news"]:
            y = section(y, "Supply and demand news", 40)
            y = bullets(y, p["news"]) - 6

    # ── last page ──
    y = page("How to read this brief", "", "Colours, words and where the information comes from")
    y = section(y, "Colours", 60)
    for tone, t in ((1, "Red, arrow up: pushes prices up, or adds to our cost."), (-1, "Green, arrow down: pushes prices down, or lowers our cost."), (0, "Grey: neutral or for information.")):
        arrow(L + 5, y + 3.4, tone, 4.8); y = para(L + 18, y, t, R - L - 18, 10) - 3
    y = section(y - 8, "Words", 60)
    for w, t in WORDS:
        h = max(14, tall(t, R - L - 108, 9.5)) + 4
        y = room(y, h)
        put(L, y, w, 9.5, True); y = para(L + 108, y, t, R - L - 108, 9.5) - 4
    y = section(y - 6, "How fresh is the information?", 60)
    put(L, y, "Source", 8.2, True, soft); put(L + 215, y, "Report date", 8.2, True, soft); put(L + 320, y, "Status", 8.2, True, soft)
    y -= 14
    for srow in brief["sources"]:
        y = room(y, 14)
        put(L, y, srow["title"], 9); put(L + 215, y, srow["date"], 9)
        ok = not srow.get("warn")
        c.setFillColor(tone_ink[-1] if ok else amber); c.circle(L + 323, y + 3, 2.6, fill=1, stroke=0)
        put(L + 331, y, lines(srow["status"], R - L - 331, size=9)[0] if tx(srow["status"]) else "", 9, color=ink if ok else amber)
        y -= 13.5
    foot(); c.save()
    return dest


def chart(c, board, p, L, R, y, put, section, para, room, col, today):
    """Six months of closes in dollars per tonne: one line, the high, the low and today."""
    f = _num(board.get("factor"))
    start = today - dt.timedelta(days=183)
    pts = [(r[0], r[1] * f) for r in board.get("closes") or [] if f and r[0] >= start and _num(r[1])]
    qd = _day(board.get("quote_date"))
    if f and _num(board.get("price")) and qd and (not pts or qd > pts[-1][0]):
        pts.append((qd, board["price"] * f))
    y = section(y, "Price over the last six months (US dollars per tonne)", 150)
    if len(pts) < 10:
        return para(L, y, "Not enough saved prices to draw the chart yet.", R - L, 10, color=col["soft"]) - 8
    x0, x1, yb, yt = L + 30, R - 58, y - 102, y - 2
    lo, hi = min(v for _d, v in pts), max(v for _d, v in pts)
    pad = (hi - lo) * .08 or 1
    a, z = lo - pad, hi + pad
    d0, span = pts[0][0], max((pts[-1][0] - pts[0][0]).days, 1)
    X = lambda d: x0 + (x1 - x0) * (d - d0).days / span
    Y = lambda v: yb + (yt - yb) * (v - a) / (z - a)
    c.setStrokeColor(col["line"]); c.setLineWidth(.5)
    for v in (lo, hi):
        c.line(x0, Y(v), x1, Y(v)); put(x0 - 5, Y(v) - 3, f"{v:,.0f}", 8, color=col["soft"], right=True)
    c.line(x0, yb, x1, yb)
    m = dt.date(d0.year + d0.month // 12, d0.month % 12 + 1, 1)
    while m <= pts[-1][0]:
        c.line(X(m), yb, X(m), yb - 3); put(X(m) + 2, yb - 10, f"{m:%b}", 8, color=col["soft"])
        m = dt.date(m.year + m.month // 12, m.month % 12 + 1, 1)
    path = c.beginPath(); path.moveTo(X(pts[0][0]), Y(pts[0][1]))
    for d, v in pts[1:]:
        path.lineTo(X(d), Y(v))
    c.setStrokeColor(col["navy"]); c.setLineWidth(1.6); c.setLineJoin(1); c.drawPath(path, fill=0, stroke=1)
    c.setFillColor(col["navy"]); c.circle(X(pts[-1][0]), Y(pts[-1][1]), 3, fill=1, stroke=0)
    put(X(pts[-1][0]) + 7, Y(pts[-1][1]) - 3, f"{pts[-1][1]:,.0f} now", 9.5, True, col["navy"])
    y = yb - 26
    parts = []
    for mv, when in ((p["week"], "over the last week"), (p["month"], "over the last month")):
        if mv and not mv["rolled"]:
            parts.append(f"{'up' if mv['pct'] > 0 else 'down'} {abs(mv['pct']):.1f}% {when}" if abs(mv["pct"]) >= .05 else f"unchanged {when}")
    where = (pts[-1][1] - lo) / (hi - lo) if hi > lo else .5
    place = "near its six-month high" if where >= .85 else "near its six-month low" if where <= .15 else "in the middle of its six-month range" if .35 <= where <= .65 else "in the upper half of its six-month range" if where > .5 else "in the lower half of its six-month range"
    txt = f"The price is {place}" + (f". It is {_join(parts)}" if parts else "") + "."
    return para(L, y, txt, R - L, 10) - 8
