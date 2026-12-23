"""Pricing deadline radar: unpriced tonnes against their last pricing date.

That date is the supplier's own (prometheus_core.price_by) or, without one, First Notice Day.

A contract priced "198 over DEC" has to be fixed (or rolled to the next month) before December's First
Notice Day — the last CBOT business day of November. For every open CBOT-based contract with tonnes still
unpriced, this works out the contract month (the contract's Futures month, its year inferred when missing),
First Notice Day and last trading day on the CBOT calendar (weekends and exchange holidays), the trading days
left to price, an alert level, the spread to the next listed month from stored quotes, and a plan: how many
lots of ``lot_mt`` that leaves per trading day.
"""

from __future__ import annotations

import calendar
import datetime as dt
import math
import re

from .cbot_contract import CONTRACT_MONTHS, contract as _contract, last_trading_day
from .contracts_position import cbot_holidays
from .price_by import price_by

MONTHS = {m.upper(): i for i, m in enumerate(calendar.month_abbr) if m}
CODES = {"F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6, "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12}
LEVELS = (("passed", "last pricing date reached — price now"), ("red", "2 trading days or fewer"),
          ("amber", "5 trading days or fewer"), ("watch", "10 trading days or fewer"), ("ok", "more than 10 days"))
LOT_MT = {"CORN": 508.02, "SOYBEAN": 544.31, "WHEAT": 544.31, "SBM": 362.87}   # 4 CBOT contracts


def base_of(c):
    return str((c or {}).get("commodity") or "").upper().split("-")[0]


def _d(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def is_business_day(day):
    return day.weekday() < 5 and day not in set(cbot_holidays(day.year))


def first_notice_day(year, month):
    """The last CBOT business day of the month before the contract month."""
    d = dt.date(year, month, 1) - dt.timedelta(days=1)
    while not is_business_day(d):
        d -= dt.timedelta(days=1)
    return d


def parse_month(label):
    """'DEC' | 'DEC-26' | 'Dec 2026' | 'March' | 'Z26' → (month, year or None); None when unreadable."""
    t = str(label or "").strip().upper()
    if not t:
        return None
    m = re.fullmatch(r"([FGHJKMNQUVXZ])\s*(\d{2}|\d{4})", t)
    if m:
        y = int(m.group(2))
        return CODES[m.group(1)], (y + 2000 if y < 100 else y)
    m = re.match(r"([A-Z]{3})[A-Z]*[\s\-/'.]*(\d{2}|\d{4})?$", t)
    if not m or m.group(1) not in MONTHS:
        return None
    y = m.group(2)
    return MONTHS[m.group(1)], ((int(y) + 2000 if len(y) == 2 else int(y)) if y else None)


def resolve_month(label, base, reference):
    """(year, month) of the futures contract a label names; a label without a year takes the first year whose
    contract is still trading on ``reference`` (the delivery date, else today)."""
    p = parse_month(label)
    months = CONTRACT_MONTHS.get(base)
    if not p or not months or p[0] not in months:
        return None
    month, year = p
    if year is None:
        ref = _d(reference) or dt.date.today()
        year = next(y for y in range(ref.year - 1, ref.year + 3) if last_trading_day(y, month) >= ref)
    return year, month


def label(year, month):
    return f"{calendar.month_abbr[month].upper()}-{str(year)[-2:]}"


def month_choices(base, today=None, n=6):
    """The next ``n`` listed months of ``base`` still trading, as 'DEC-26' labels (for a dropdown)."""
    today = _d(today) or dt.date.today()
    months, out, y = CONTRACT_MONTHS.get(base) or (), [], today.year
    while months and len(out) < n:
        for m in months:
            if last_trading_day(y, m) >= today and len(out) < n:
                out.append(label(y, m))
        y += 1
    return out


def normalise_month(text, base, reference=None):
    """'DEC' → 'DEC-26' (year inferred), '' → ''. Unreadable text is returned unchanged."""
    if not str(text or "").strip():
        return ""
    r = resolve_month(text, base, reference)
    return label(*r) if r else str(text).strip()


def trading_days_left(today, fnd):
    """CBOT business days from ``today`` (included) to the day before First Notice Day."""
    n, d = 0, today
    while d < fnd:
        if is_business_day(d):
            n += 1
        d += dt.timedelta(days=1)
    return n


def next_month(base, year, month):
    months = CONTRACT_MONTHS[base]
    later = [m for m in months if m > month]
    return (year, later[0]) if later else (year + 1, months[0])


def level_of(days, passed):
    if passed:
        return "passed"
    return "red" if days <= 2 else "amber" if days <= 5 else "watch" if days <= 10 else "ok"


def priced_mt(c):
    return sum(float(l.get("qty_mt") or 0.0) for l in (c.get("pricing_lots") or []) if isinstance(l, dict))


def deadline_key(cid, base, futures):
    """The key Market desk saves a contract month's deadline under."""
    return f"{cid}|{base}|{futures}"


def contract_deadline(cid, c, today=None, deadlines=None):
    """price_by for a contract of the book, with its first notice day and any date saved on Market desk
    (``deadlines``: {deadline_key: ISO date}). Adds "fnd" and "days_left" (trading days, the last one included)."""
    today, base = _d(today) or dt.date.today(), base_of(c)
    ym = resolve_month(c.get("futures_month"), base, c.get("delivery_date") or c.get("storage_start") or today)
    fnd = first_notice_day(*ym) if ym else None
    out = price_by(c, fnd, (deadlines or {}).get(deadline_key(cid, base, label(*ym))) if ym else None)
    end = out["date"]
    if end and out["kind"] == "Deadline":
        end += dt.timedelta(days=1)            # the last pricing date itself may still be used; first notice day may not
    out.update(fnd=fnd, days_left=trading_days_left(today, end) if end else None, passed=bool(end and today >= end))
    return out


def radar(contracts, today=None, quotes=None, deadlines=None):
    """{rows, months, alerts}. rows: one per open contract with unpriced tonnes; months: totals per base,
    futures month and last pricing date; alerts: (priority, title, action) — High within 5 trading days of that
    date or past it, Medium within 10. ``deadlines``: dates saved on Market desk. ``quotes``: {yahoo
    symbol: price}, e.g. the stored futures curve, for the spread to the next month."""
    today = _d(today) or dt.date.today()
    quotes = quotes or {}
    rows = []
    for cid, c in (contracts or {}).items():
        if not isinstance(c, dict) or str(c.get("status") or "Open").strip().lower() == "closed":
            continue
        base = base_of(c)
        if base not in CONTRACT_MONTHS:
            continue
        qty = float(c.get("qty_mt") or 0.0)
        unpriced = max(qty - priced_mt(c), 0.0)
        if unpriced <= 0.5:
            continue
        row = {"contract_id": cid, "contract": c.get("name") or cid, "supplier": c.get("supplier") or "",
               "base": base, "qty": qty, "priced": qty - unpriced, "unpriced": unpriced,
               "month_text": str(c.get("futures_month") or "").strip()}
        ym = resolve_month(row["month_text"], base, c.get("delivery_date") or c.get("storage_start") or today)
        if not ym:
            row.update(level="no month", futures="", note="no futures month on the contract — the deadline is "
                       "unknown; set it on the contract")
            rows.append(row)
            continue
        y, m = ym
        by, ltd = contract_deadline(cid, c, today, deadlines), last_trading_day(y, m)
        fnd, days = by["fnd"], by["days_left"]
        lot = LOT_MT.get(base, 500.0)
        lots = math.ceil(unpriced / lot - 1e-9)
        ny, nm = next_month(base, y, m)
        this_q, next_q = quotes.get(_contract(base, y, m)["symbol"]), quotes.get(_contract(base, ny, nm)["symbol"])
        row.update(futures=label(y, m), fnd=fnd, deadline=by["date"], deadline_kind=by["kind"], basis=by["basis"],
                   missing=by["missing"], last_trading_day=ltd, days_left=days,
                   level=level_of(days, by["passed"]), lots=lots, lot_mt=lot,
                   per_day=(math.ceil(lots / days) if days else lots), next_futures=label(ny, nm),
                   spread=(next_q - this_q) if this_q is not None and next_q is not None else None)
        rows.append(row)
    order = {"passed": 0, "red": 1, "amber": 2, "watch": 3, "ok": 4, "no month": 5}
    rows.sort(key=lambda r: (order.get(r["level"], 9), r.get("days_left", 99), -r["unpriced"]))
    months = {}
    for r in rows:
        if not r.get("futures"):
            continue
        g = months.setdefault((r["base"], r["futures"], r["deadline"], r["deadline_kind"]), {
            "base": r["base"], "futures": r["futures"], "fnd": r["fnd"], "days_left": r["days_left"],
            "deadline": r["deadline"], "deadline_kind": r["deadline_kind"],
            "level": r["level"], "unpriced": 0.0, "contracts": 0, "next_futures": r["next_futures"],
            "spread": r["spread"], "lot_mt": r["lot_mt"]})
        g["unpriced"] += r["unpriced"]
        g["contracts"] += 1
    for g in months.values():
        g["lots"] = math.ceil(g["unpriced"] / g["lot_mt"] - 1e-9)
        g["per_day"] = math.ceil(g["lots"] / g["days_left"]) if g["days_left"] else g["lots"]
    alerts = []
    for g in sorted(months.values(), key=lambda g: g["deadline"]):
        if g["level"] not in ("passed", "red", "amber", "watch"):
            continue
        when, own = f"{g['deadline']:%a %d %b}", g["deadline_kind"] == "Deadline"
        what = "the last pricing date" if own else "First Notice Day"
        spread = f" · {g['next_futures']} is {g['spread']:+.2f} vs {g['futures']}" if g["spread"] is not None else ""
        title = (f"{g['unpriced']:,.0f} MT {g['base']} unpriced on {g['futures']} ({g['contracts']} contract"
                 f"{'s' if g['contracts'] != 1 else ''}) — "
                 + (f"{what[0].upper()}{what[1:]} {when} has passed" if g["level"] == "passed"
                    else f"{g['days_left']} trading day{'s' if g['days_left'] != 1 else ''} to {what} ({when})"))
        action = ((f"Price ≈ {g['per_day']} lot(s) of {g['lot_mt']:,.0f} MT a day ({g['lots']} lots in all), "
                   + ("or agree a later date with the supplier" if own else
                      f"or roll to {g['next_futures']} with the supplier") if g["level"] != "passed"
                   else "Price now, or agree a later date with the supplier" if own
                   else f"Price or roll to {g['next_futures']} now") + ("" if own else spread))
        alerts.append(("High" if g["level"] in ("passed", "red", "amber") else "Medium", title, action))
    for r in rows:
        if r["level"] == "no month":
            alerts.append(("Medium", f"{r['contract']}: {r['unpriced']:,.0f} MT unpriced with no futures month",
                           "Set the contract's Futures month so its pricing deadline is tracked"))
    return {"rows": rows, "months": sorted(months.values(), key=lambda g: g["deadline"]), "alerts": alerts}


def quote_for_contract(c, curve_rows=None, front=None, today=None):
    """The CBOT quote for the futures month on contract ``c`` (a rolled contract is valued on its own month,
    not the front month). ``curve_rows``: stored futures-curve rows ({symbol, price, as_of, source}); ``front``:
    the front quote as {symbol, price, as_of, source}. Returns {price, futures, symbol, as_of, source, matched,
    note}; matched is False when the contract's month is not quoted and the front month was used instead."""
    base = base_of(c)
    today = _d(today) or dt.date.today()
    front = front or {}
    by_symbol = {}
    for r in curve_rows or ():
        p = r.get("price") if isinstance(r, dict) else None
        if r.get("symbol") and isinstance(p, (int, float)) and not isinstance(p, bool):
            by_symbol[str(r["symbol"]).upper()] = r
    out = {"price": front.get("price"), "futures": "", "symbol": front.get("symbol") or "",
           "as_of": front.get("as_of") or "", "source": front.get("source") or "", "matched": False, "note": ""}
    ym = resolve_month((c or {}).get("futures_month"), base, (c or {}).get("delivery_date")
                       or (c or {}).get("storage_start") or today)
    if not ym:
        out["note"] = "no futures month on the contract — front month used"
        return out
    k = _contract(base, *ym)
    out["futures"] = k["futures"]
    if str(front.get("symbol") or "").upper() == k["symbol"].upper() and front.get("price") is not None:
        out.update(symbol=k["symbol"], matched=True)
        return out
    row = by_symbol.get(k["symbol"].upper())
    if row:
        out.update(price=float(row["price"]), symbol=k["symbol"], as_of=row.get("as_of") or out["as_of"],
                   source=row.get("source") or out["source"], matched=True)
        return out
    out["note"] = f"{k['futures']} not quoted — front month used; refresh the futures curve"
    return out


def open_premium(c):
    """Premium (¢/bu or $/st) of the unpriced remainder: after a roll it differs from the priced lots
    (``open_premium_cents``); otherwise the contract premium."""
    for k in ("open_premium_cents", "premium_cents"):
        v = (c or {}).get(k)
        try:
            if v not in (None, ""):
                return float(v)
        except (TypeError, ValueError):
            pass
    return None


def blended_cif(lots, qty, live_cbot, open_prem, factor):
    """CIF $/MT of a part-priced contract: each priced lot at its own fixed CBOT + premium, the unpriced
    remainder at the live CBOT of its (possibly rolled) month + the remainder premium. A lot without a fixed
    CBOT is marked at the live CBOT with its own premium. Returns None when the lots carry no quantities or a
    needed number is missing; else {cif, priced_mt, unpriced_mt, priced_cbot, priced_premium, formula}."""
    def f(v):
        try:
            return None if v in (None, "") else float(v)
        except (TypeError, ValueError):
            return None
    qty = f(qty) or 0.0
    rows = [(f(l.get("qty_mt")), f(l.get("cbot")), f(l.get("premium_cents"))) for l in lots or ()
            if isinstance(l, dict)]
    rows = [r for r in rows if r[0] and r[0] > 0]
    if qty <= 0 or not rows or not factor:
        return None
    priced = min(sum(r[0] for r in rows), qty)
    scale = priced / sum(r[0] for r in rows)          # lots over the contract quantity are capped to it
    total, w_cbot, w_prem = 0.0, 0.0, 0.0
    for q, cb, pr in rows:
        cb = cb if cb is not None else live_cbot
        pr = pr if pr is not None else open_prem
        if cb is None or pr is None:
            return None
        q *= scale
        total += q * (cb + pr)
        w_cbot += q * cb
        w_prem += q * pr
    unpriced = max(qty - priced, 0.0)
    if unpriced > 1e-6:
        if live_cbot is None or open_prem is None:
            return None
        total += unpriced * (live_cbot + open_prem)
    pc, pp = w_cbot / priced, w_prem / priced
    formula = f"{priced:,.0f} MT priced ({pc:.2f}+{pp:.2f})"
    if unpriced > 1e-6:
        formula += f" + {unpriced:,.0f} MT open ({live_cbot:.2f}+{open_prem:.2f})"
    return {"cif": total / qty * factor, "priced_mt": priced, "unpriced_mt": unpriced, "priced_cbot": pc,
            "priced_premium": pp, "formula": formula + f" ×{factor:.5g}"}
