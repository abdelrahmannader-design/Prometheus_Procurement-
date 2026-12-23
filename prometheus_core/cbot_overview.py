"""CBOT fixed vs consumption — a one-screen-wide overview for one commodity.

The management workbook's consumption-day sheets repeat a contract's terms on every day and run to
forty-odd columns. This writes the same figures so that nothing needs scrolling sideways:

* **Fixed consumption** — one block per contract: its terms once (fixed CBOT, premium, factor, CIF,
  FX, discharge, clearance, landed cost), then one slim row per consumption day (CBOT that day, the
  difference to the fixed CBOT, USD and EGP, local price and the spread to our landed cost).
* **Not fixed consumption** — the same for tonnes consumed from contracts not fixed yet, against the
  latest CBOT (indicative).
* **Open contracts** — for each open contract, CBOT and market FX day by day from a few trading days
  before the contract's date to today, with the change per day and since that date, and what they do
  to our price and the saving at today's contract terms.
* **Summary** — one row per contract, read from the blocks.

Inputs are values (yellow); every derived figure is a formula with its result stored beside it.
``model`` is the management report model (``mgmt_report.build``); the open-contract trails are
prepared by the caller, which owns the date lookups.
"""
from __future__ import annotations

import datetime as dt

NAVY, GREEN, RED, GREY = "1F3A5F", "1A7A1A", "B3261E", "6B7280"
INPUT_FILL, HEAD_FILL, TOTAL_FILL, LEAD_FILL, DAY0_FILL = "FFFBEA", "DCE6F2", "E8EEF6", "E2E2E2", "FFE9A8"
F0, F2, F4 = "#,##0;-#,##0", "#,##0.00;-#,##0.00", "0.0000"
S0, S2 = "[>=0.5]+#,##0;[<=-0.5]-#,##0;0", "[>=0.005]+#,##0.00;[<=-0.005]-#,##0.00;0.00"
DF = "yyyy-mm-dd"
EPOCH = dt.date(1899, 12, 30)
SHEETS = ("Summary", "Receiving date", "Fixed consumption", "Fixed till pricing", "Not fixed consumption",
          "Open contracts")
RECV_FILL = "E3F1E5"
RECV_FMT = '"Received "yyyy-mm-dd'


def _n(v):
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _d(v):
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _sub(a, b):
    return a - b if None not in (a, b) else None


def _mul(*xs):
    out = 1.0
    for x in xs:
        if x is None:
            return None
        out *= x
    return out


def result_of(diff, band):
    if diff is None:
        return ""
    return "Advantage" if diff >= band else "Missed opportunity" if diff <= -band else "Neutral"


LOW_TAG, HIGH_TAG = "Lowest · best day to price", "Highest · dearest day"


def day_point(diff, band, tag=""):
    """How good a day was as a pricing point for a buyer: ``diff`` = that day's CBOT − our fixing."""
    if tag:
        return tag
    if diff is None:
        return ""
    return "Cheaper than our fixing" if diff <= -band else "Dearer than our fixing" if diff >= band else "About our fixing"


def our_fixing(diff, band):
    """Our fixing against a benchmark: ``diff`` = benchmark CBOT − our fixing (positive = we fixed below it)."""
    if diff is None:
        return ""
    return ("We fixed below the average" if diff >= band else "We fixed above the average" if diff <= -band
            else "In line with the average")


def vs_market(diff, band):
    """Our fixing against the market of one day: ``diff`` = that day's CBOT − our fixing."""
    if diff is None:
        return ""
    return ("We fixed below the market" if diff >= band else "We fixed above the market" if diff <= -band
            else "In line with the market")


def fix_now(diff, band):
    """A contract not fixed yet: ``diff`` = the CBOT on its receiving date − the latest CBOT."""
    if diff is None:
        return ""
    return ("Cheaper to fix now (indicative)" if diff >= band else "Dearer to fix now (indicative)" if diff <= -band
            else "About the same now (indicative)")


def fixed_blocks(model, base="CORN"):
    """Consumption of fixed contracts, grouped so that every block has one set of terms.

    A contract whose terms change between days (lots) gets one block per set of terms.
    """
    sav = {(r.get("contract_id"), r.get("date")): r for r in model.get("savings") or []}
    cons = {c.get("id"): c for c in model.get("contracts") or []}
    blocks, cur = [], None
    rows = sorted((r for r in model.get("cbot") or [] if r.get("base") == base and r.get("assessable", True)
                   and _n(r.get("fix")) is not None), key=lambda r: (r.get("contract_id") or "", r.get("date") or ""))
    for r in rows:
        s = sav.get((r.get("contract_id"), r.get("date"))) or {}
        terms = {"fix": _n(r.get("fix")), "fix_type": r.get("fix_type") or "", "premium": _n(r.get("premium")),
                 "factor": _n(r.get("factor")), "cif": _n(s.get("cif_used")) if s else _n(r.get("cif")),
                 "fx": _n(r.get("fx")), "discharge": _n(s.get("discharge")), "clearance": _n(s.get("clearance")),
                 "freight": _n(s.get("freight")), "futures": r.get("futures") or "", "unit": r.get("unit") or "",
                 "win_cbot": _n(r.get("win_cbot")), "win_start": r.get("win_start") or "", "win_end": r.get("win_end") or ""}
        key = (r.get("contract_id"), tuple(sorted((k, str(v)) for k, v in terms.items())))
        if cur is None or cur["key"] != key:
            c = cons.get(r.get("contract_id")) or {}
            cur = {"key": key, "contract_id": r.get("contract_id"), "contract": r.get("contract") or r.get("contract_id"),
                   "supplier": r.get("supplier") or c.get("supplier") or "", "commodity": r.get("commodity") or "",
                   "qty_mt": _n(c.get("qty_mt")), "open": bool(c.get("is_open")), "days": [], **terms}
            blocks.append(cur)
        cur["days"].append({"date": _d(r.get("date")), "mt": _n(r.get("mt")), "cbot": _n(r.get("cbot")),
                            "local_excl": _n(s.get("local_excl"))})
    blocks.sort(key=lambda b: b["days"][0]["date"] or dt.date.min, reverse=True)
    return blocks


def unfixed_blocks(model, base="CORN"):
    """Consumption of contracts not fixed yet (indicative against the latest CBOT)."""
    sav = {(r.get("contract_id"), r.get("date")): r for r in model.get("savings") or []}
    cons = {c.get("id"): c for c in model.get("contracts") or []}
    blocks, cur = [], None
    rows = sorted((r for r in model.get("cbot_unfixed") or [] if r.get("base") == base),
                  key=lambda r: (r.get("contract_id") or "", r.get("date") or ""))
    for r in rows:
        s = sav.get((r.get("contract_id"), r.get("date"))) or {}
        terms = {"premium": _n(r.get("premium")), "factor": _n(r.get("factor")), "latest": _n(r.get("latest_cbot")),
                 "latest_date": r.get("latest_cbot_date") or "", "latest_live": bool(r.get("latest_cbot_live")),
                 "fx": _n(r.get("fx")), "discharge": _n(s.get("discharge")), "clearance": _n(s.get("clearance")),
                 "freight": _n(s.get("freight")), "futures": r.get("futures") or ""}
        key = (r.get("contract_id"), tuple(sorted((k, str(v)) for k, v in terms.items())))
        if cur is None or cur["key"] != key:
            c = cons.get(r.get("contract_id")) or {}
            cur = {"key": key, "contract_id": r.get("contract_id"), "contract": r.get("contract") or r.get("contract_id"),
                   "supplier": s.get("supplier") or c.get("supplier") or "", "commodity": s.get("commodity") or c.get("commodity") or "",
                   "qty_mt": _n(c.get("qty_mt")), "open": bool(c.get("is_open")), "days": [], **terms}
            blocks.append(cur)
        cur["days"].append({"date": _d(r.get("date")), "mt": _n(r.get("mt")), "cbot": _n(r.get("cbot")),
                            "cif_used": _n(s.get("cif_used")), "local_excl": _n(s.get("local_excl"))})
    blocks.sort(key=lambda b: b["days"][0]["date"] or dt.date.min, reverse=True)
    return blocks


def received_unfixed_blocks(model, receipts, base="CORN", skip=()):
    """Blocks for contracts that are received (a receiving date in ``receipts``) and not fixed, but have no
    consumption yet: their days come from the receipt window, compared with the latest CBOT."""
    live = ((model.get("live_cbot") or {}).get(base) or {})
    latest, l_time = _n(live.get("price")), str(live.get("time") or "")[:10]
    out = []
    for c in model.get("contracts") or []:
        cid = c.get("id")
        rv = (receipts or {}).get(cid) or {}
        if (cid in skip or c.get("base") != base or not _d(rv.get("date"))
                or str(c.get("pricing_status") or "").upper() == "PRICED" or (c.get("fix") or {}).get("fixed")):
            continue
        fac = _n((c.get("fix") or {}).get("factor"))
        prem = _n(c.get("premium"))
        cif = ((latest + prem) * fac) if None not in (latest, prem, fac) else None
        out.append({"key": (cid, "received"), "contract_id": cid, "contract": c.get("contract") or cid,
                    "supplier": c.get("supplier") or "", "commodity": c.get("commodity") or "", "qty_mt": _n(c.get("qty_mt")),
                    "open": bool(c.get("is_open")), "premium": prem, "factor": fac, "latest": latest, "latest_date": l_time,
                    "latest_live": bool(live), "fx": _n(c.get("fx")), "discharge": _n(c.get("discharge_egp_mt")),
                    "clearance": _n(c.get("clearance_egp_mt")), "freight": _n(c.get("freight_egp_mt")),
                    "futures": (((c.get("contract_month") or {}).get("code") if isinstance(c.get("contract_month"), dict)
                                 else c.get("contract_month")) or c.get("futures_month") or ""), "days": [],
                    "seed_cif": cif})
    return out


def merge_window(days, rv, carry=()):
    """A block's consumption days plus every day of its receipt window (receiving date → last pricing
    day before the contract was closed, or today while it is open), oldest first. A day without
    consumption has no MT. ``carry``: per-day terms taken from the nearest consumption day."""
    if not rv:
        return list(days)
    by = {d["date"]: dict(d) for d in days}
    win = rv.get("window") or [{"date": rv.get("date"), "cbot": rv.get("cbot"), "local_excl": rv.get("local_excl")}]
    for w in win:
        dd = _d(w.get("date"))
        if dd and dd not in by:
            by[dd] = {"date": dd, "mt": None, "cbot": _n(w.get("cbot")), "local_excl": _n(w.get("local_excl")),
                      "mfx": _n(w.get("market_fx"))}
        elif dd:
            by[dd].setdefault("mfx", _n(w.get("market_fx")))
    out = [by[k] for k in sorted(by)]
    for k in carry:
        last = next((d.get(k) for d in out if d.get(k) is not None), None)
        for d in out:
            if d.get(k) is None:
                d[k] = last
            else:
                last = d[k]
    return out


def receiving_text(start, end):
    """'received 2026-10-26 to 2026-10-30' — the receiving period from its first to its last day."""
    if not start:
        return ""
    return f"received {start}" + (f" to {end}" if end else " (end not entered)")


def fifo_consumption_dates(draws, lots, today, basis=""):
    """First and last consumption day of each contract on the app's FIFO walk.

    ``draws``: the walk's withdrawals ({date, mt, lot_id 'CONTRACT-<id>'}), run past ``today`` so the stock
    still on hand is followed to its end at the same daily rate; ``lots``: the walk's lots (original_mt).
    Returns {contract id: {first, last, used_mt (by today), qty, finished, first_projected, last_projected,
    basis}}; ``last`` is '' when the walk ends before the contract is used up."""
    today = str(today)[:10]
    # contract_mt: the whole contract when only part of it has arrived, so a part used up is not "finished"
    qty = {str(l.get("lot_id"))[9:]: float(l.get("contract_mt") or l.get("original_mt") or 0.0) for l in lots or []
           if str(l.get("lot_id") or "").startswith("CONTRACT-")}
    landed = {str(l.get("lot_id"))[9:]: str(l.get("delivery_date") or "")[:10] for l in lots or []
              if str(l.get("lot_id") or "").startswith("CONTRACT-")}
    out = {}
    for d in draws or []:
        lid = str(d.get("lot_id") or "")
        if not lid.startswith("CONTRACT-") or not d.get("mt"):
            continue
        day, mt = str(d.get("date"))[:10], float(d["mt"])
        rec = out.setdefault(lid[9:], {"first": day, "last": day, "used_mt": 0.0, "drawn_mt": 0.0})
        rec["first"], rec["last"] = min(rec["first"], day), max(rec["last"], day)
        rec["drawn_mt"] += mt
        if day <= today:
            rec["used_mt"] += mt
    for cid, rec in out.items():
        q = qty.get(cid)
        rec.update(qty=q, finished=q is None or rec["drawn_mt"] >= q - 0.5, basis=basis, fifo_from=landed.get(cid, ""))
        if not rec["finished"]:
            rec["last"] = ""
        rec["first_projected"] = rec["first"] > today
        rec["last_projected"] = bool(rec["last"]) and rec["last"] > today
    return out


def consumption_text(cd):
    """'consumed (FIFO) 2026-10-26 to 2026-11-03', or the projected part marked as such."""
    if not cd:
        return ""
    first, last = cd.get("first") or "", cd.get("last") or ""
    if not last:
        end = "end beyond the projection"
    elif cd.get("last_projected"):
        end = f"ends ~{last} (projected)"
    else:
        end = f"to {last}"
    if cd.get("first_projected"):
        return f"consumption (FIFO) starts ~{first}, {end}"
    if cd.get("last_projected") or not last:
        return f"consumed (FIFO) from {first}, {end}"
    return f"consumed (FIFO) {first} {end}"


def status_text(rv, still_open=False):
    """'received X → last lot priced Y · closed in the app Z' for a contract block's header.

    The app's closed date is the day the contract's status was set to Closed, not a pricing event, so
    the last priced lot leads when there is one; a Closed contract without a recorded date says so."""
    if not rv:
        return "  ·  still open" if still_open else ""
    lots = lots_by_day(rv.get("lots"))
    last = max(lots) if lots else None
    closed, is_closed = rv.get("closed") or "", bool(rv.get("closed_status") or rv.get("closed"))
    cons = consumption_text(rv.get("consumption"))
    head = f"  ·  {receiving_text(rv.get('date'), rv.get('receiving_end'))}" + (f"  ·  {cons}" if cons else "") + " → "
    if last:
        tail = f"last lot priced {last.isoformat()}"
        if closed:
            tail += f"  ·  closed in the app {closed}"
        elif is_closed:
            tail += "  ·  closed (date not recorded)"
        return head + tail
    if closed:
        return head + f"closed in the app {closed}"
    return head + ("closed (date not recorded)" if is_closed else "still open")


def lots_by_day(lots):
    """{date: tonnes priced that day} from a contract's pricing lots ([{date, mt}])."""
    out = {}
    for x in lots or []:
        d, mt = _d(x.get("date")), _n(x.get("mt") if x.get("mt") is not None else x.get("qty_mt"))
        if d and mt:
            out[d] = out.get(d, 0.0) + mt
    return out


MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11,
          "DEC": 12}


def first_notice_day(futures):
    """First notice day of a CBOT grain future such as 'DEC-26': the last business day of the month
    before the contract month (weekends only; exchange holidays are not known here). None if unreadable."""
    try:
        mon, yy = str(futures).upper().replace(" ", "").split("-")[:2]
        month, year = MONTHS[mon[:3]], 2000 + int(yy[-2:])
    except (KeyError, ValueError):
        return None
    d = dt.date(year, month, 1) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def lead_days(trading_days, ref, n=3):
    """The ``n`` trading days before ``ref`` (ISO dates, oldest first)."""
    before = sorted(d for d in set(trading_days or []) if d < ref)
    return before[-n:] if n > 0 else []


def write_overview(model, path, base="CORN", open_trails=None, lead=3, receipts=None, only=None, position=None,
                   mtm=None):
    """Write the workbook. ``open_trails``: one dict per open contract with keys contract_id, contract,
    supplier, commodity, mt, pricing, entered, storage_start, day0 (ISO), premium, factor, fixed_cif,
    fixed_fx, fx_basis, discharge, clearance, other_fee and days: [{date, cbot, market_fx, local_excl,
    mode}] oldest first. ``receipts``: {contract_id: {date (ISO, '' = not received yet), vessel, shipment, cbot
    (close on that date), local_excl, contract, supplier, mt}}: each contract is then also compared on its
    receiving date, side by side with its consumption days. ``only``: limit to these contract ids.
    ``position``: {rows, factor, fx, cbot, rate_note} from prometheus_core.contracts_position — adds the
    "Contracts position" sheet first and opens the workbook on it.
    Returns the counts written."""
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L

    from .xlsx_cache import store_formula_results

    band = _n((model.get("options") or {}).get("neutral_cbot")) or 1.0
    fixed, unfixed = fixed_blocks(model, base), unfixed_blocks(model, base)
    opens = sorted(open_trails or [], key=lambda t: (t.get("day0") or "", t.get("contract") or ""), reverse=True)
    rc = receipts or {}
    if only is not None:
        only = set(only)
        fixed = [b for b in fixed if b["contract_id"] in only]
        unfixed = [b for b in unfixed if b["contract_id"] in only]
        opens = [t for t in opens if t.get("contract_id") in only]
        rc = {k: v for k, v in rc.items() if k in only}
    extra = received_unfixed_blocks(model, rc, base, skip={b["contract_id"] for b in fixed + unfixed})
    unfixed = sorted(unfixed + extra, key=lambda b: (b["days"][0]["date"] if b["days"] else _d((rc.get(b["contract_id"]) or {}).get("date"))) or dt.date.min,
                     reverse=True)
    n_blocks = {}
    for b in fixed + unfixed:
        n_blocks[b["contract_id"]] = n_blocks.get(b["contract_id"], 0) + 1
    vessel_of = lambda cid: (rc.get(cid) or {}).get("vessel") or ""
    recv_of = lambda cid: (rc.get(cid) or {}) if _d((rc.get(cid) or {}).get("date")) else None
    as_of = model.get("as_of") or dt.date.today().isoformat()
    unit = next((b["unit"] for b in fixed if b.get("unit")), "¢/bu")

    wb = Workbook()
    cache = {}
    thin = Side(style="thin", color="C9D3E0")

    def put(ws, r, c, v, fmt=None, bold=False, color=None, fill=None, italic=False, size=None, inp=False, wrap=False,
            align=None):
        cell = ws.cell(r, c, v)
        if fmt:
            cell.number_format = fmt
        if bold or color or italic or size:
            cell.font = Font(bold=bold, color=color, italic=italic, size=size)
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
        elif inp and v is not None:
            cell.fill = PatternFill("solid", fgColor=INPUT_FILL)
        if wrap or align:
            cell.alignment = Alignment(wrap_text=wrap, vertical="center", horizontal=align)
        return cell

    def f(ws, r, c, formula, value, fmt=None, **kw):
        put(ws, r, c, formula, fmt, **kw)
        if isinstance(value, dt.date):
            value = (value - EPOCH).days
        cache.setdefault(ws.title, {})[f"{L(c)}{r}"] = "" if value is None else value

    def heads(ws, r, labels, fill=HEAD_FILL, height=44):
        for i, h in enumerate(labels, start=1):
            c = put(ws, r, i, h, bold=True, fill=fill, wrap=True, align="center")
            c.border = Border(bottom=thin)
        ws.row_dimensions[r].height = height

    def bar(ws, r, text, ncol):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncol)
        c = put(ws, r, 1, text, bold=True, color="FFFFFF", fill=NAVY, size=11)
        c.alignment = Alignment(vertical="center")
        ws.row_dimensions[r].height = 20

    def signs_inv(ws, ref):
        """A buyer's colours for a price or a rate: lower (negative) is cheaper = green, higher = red."""
        ws.conditional_formatting.add(ref, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=GREEN)))
        ws.conditional_formatting.add(ref, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=RED)))

    def signs(ws, ref):
        ws.conditional_formatting.add(ref, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=RED)))
        ws.conditional_formatting.add(ref, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=GREEN)))

    def sheet(title, text, sub, widths, span=None):
        ws = wb.active if title == SHEETS[0] else wb.create_sheet(title)
        ws.title = title
        put(ws, 1, 1, text, bold=True, size=15, color=NAVY)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=span or len(widths))
        put(ws, 2, 1, sub, italic=True, color=GREY, wrap=True)
        ws.row_dimensions[2].height = 15 * max(1, -(-len(sub) // int(sum(widths) * 1.15)))
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[L(i)].width = w
        return ws

    isn = lambda *cells: "AND(" + ",".join(f"ISNUMBER({c})" for c in cells) + ")"
    BAND = "Summary!$C$6"
    day_f = lambda cell: (f'=IF(ISNUMBER({cell}),IF({cell}<=-{BAND},"Cheaper than our fixing",IF({cell}>={BAND},'
                          f'"Dearer than our fixing","About our fixing")),"")')
    res_f = lambda cell: (f'=IF(ISNUMBER({cell}),IF({cell}>={BAND},"Advantage",IF({cell}<=-{BAND},"Missed opportunity",'
                          f'"Neutral")),"")')
    money = lambda v: "—" if v is None else f"{v:,.0f}"

    ws0 = sheet("Summary", f"{base} — CBOT fixed vs consumption", f"As of {as_of} · open and closed {base} contracts · "
                "consumption days and receiving date side by side · yellow = input, everything else is a formula",
                [26, 16, 19, 10, 12, 12, 10, 10, 11, 11, 16, 12, 10, 11, 11, 16, 10, 11, 12, 10, 10, 11, 10, 12, 11], span=16)
    wr_ = sheet("Receiving date", f"{base} — each contract on its receiving date",
                "Our fixed CBOT against the CBOT on the day the cargo was received (the last close before it when that day "
                "is not a trading day), on the whole contract quantity. GREEN = we fixed below the market of that day (we "
                "paid less than the market); RED = we fixed above it. A contract not fixed yet is compared with the latest "
                "CBOT instead: green = it is cheaper to fix now than it was on the receiving date (indicative).",
                [24, 15, 20, 12, 8, 12, 10, 8, 10, 10, 11, 9, 11, 13, 11, 31, 14, 14, 14, 40])

    # ── Fixed consumption: pricing days and the market from the receiving date to the window end ──
    W = [20, 9, 11, 11, 10, 12, 12, 12, 13, 13, 26, 11, 12, 12]
    FXD = "[>=0.00005]+0.0000;[<=-0.00005]-0.0000;0.0000"
    fut = next((b["futures"] for b in fixed if b.get("futures")), "")
    fnd = first_notice_day(fut)
    wf = sheet("Fixed consumption", f"{base} — fixed contracts: pricing days and the market from receiving date to today",
               "A contract's terms are shown once, above its days. MT = the lots priced on that date. Days run from the "
               "receiving date (green) to the window end date in C3 (today while the pricing window is open; your pricing "
               "deadline once it passes), trading days only. Each day is shown as a pricing point for a buyer: GREEN = "
               "that day's CBOT (or market FX) was below our fixing, a cheaper day to price; RED = above it, a dearer day. "
               "The lowest CBOT of the window is the best day to price, the highest the dearest. How our own fixing did "
               "is said in words on the average row under each contract. Local and landed cost exclude inland transport.", W)
    wf.row_dimensions[2].height = 75
    w_end = _d(as_of) or dt.date.today()
    put(wf, 3, 1, "Window end date", bold=True)
    put(wf, 3, 3, w_end, DF, inp=True)
    put(wf, 3, 4, "today while the pricing window is open" + (
        f" · set it to your {fut} pricing deadline once that passes" + (f" (first notice day {fnd.day} {fnd:%b %Y} at the latest)" if fnd else "")
        if fut else " · set it to your pricing deadline once that passes") + ", then add the new days below each contract",
        italic=True, color=GREY, wrap=True)
    wf.merge_cells(start_row=3, start_column=4, end_row=3, end_column=14)
    wf.row_dimensions[3].height = 30
    WE = "'Fixed consumption'!$C$3"
    refs_fixed = []
    r = 4
    for b in fixed:
        rv = recv_of(b["contract_id"])
        lots = lots_by_day((rc.get(b["contract_id"]) or {}).get("lots"))
        if rv and rv.get("pricing_window"):
            days = [{"date": _d(w["date"]), "mt": None, "cbot": _n(w.get("cbot")), "local_excl": _n(w.get("local_excl")),
                     "fx": _n(w.get("market_fx")), "trading": bool(w.get("trading", True))} for w in rv["pricing_window"]]
        else:
            days = [dict(d, mt=None, fx=None, trading=True) for d in merge_window(b["days"], rv)]
        have = {d["date"] for d in days}
        for ld in sorted(lots):                      # a lot priced on a day that is not listed gets its own row
            if ld not in have:
                days.append({"date": ld, "mt": None, "cbot": None, "local_excl": None, "fx": None, "trading": True})
        days.sort(key=lambda d: d["date"])
        for d in days:
            d["mt"] = lots.get(d["date"])
        mt_tot = sum(d["mt"] or 0 for d in days)
        bar(wf, r, f"{b['contract']}  ·  {b['supplier']}  ·  {b['commodity']}  ·  "
                   f"{money(b['qty_mt'])} MT  ·  {b['futures']}  ·  {b['fix_type'] or 'Fixed'} CBOT fixing"
                   + (f"  ·  vessel {vessel_of(b['contract_id'])}" if vessel_of(b["contract_id"]) else "")
                   + status_text(rv, b["open"]), 14)
        heads(wf, r + 1, [f"Fixed CBOT {unit}", f"Premium {unit}", "Factor to $/MT", "CIF $/MT", "FX (contract)",
                          "CIF EGP/MT", "Discharge", "Clearance", "Landed excl. transport", "Inland freight",
                          "Landed incl. transport"])
        t = r + 2
        cif_egp = _mul(b["cif"], b["fx"])
        landed_x = (cif_egp + (b["discharge"] or 0) + (b["clearance"] or 0)) if cif_egp is not None else None
        implied = b["fix_type"] == "Implied" and None not in (b["cif"], b["factor"], b["premium"])
        fix = b["cif"] / b["factor"] - b["premium"] if implied else b["fix"]
        if implied:
            f(wf, t, 1, f"=D{t}/C{t}-B{t}", fix, F2, bold=True)
        else:
            put(wf, t, 1, b["fix"], F2, inp=True, bold=True)
        put(wf, t, 2, b["premium"], F2, inp=True); put(wf, t, 3, b["factor"], F4, inp=True)
        put(wf, t, 4, b["cif"], F2, inp=True); put(wf, t, 5, b["fx"], F4, inp=True)
        f(wf, t, 6, f'=IF({isn(f"D{t}", f"E{t}")},D{t}*E{t},"")', cif_egp, F0)
        put(wf, t, 7, b["discharge"], F0, inp=True); put(wf, t, 8, b["clearance"], F0, inp=True)
        f(wf, t, 9, f'=IF(ISNUMBER(F{t}),F{t}+G{t}+H{t},"")', landed_x, F0, bold=True)
        put(wf, t, 10, b["freight"], F0, inp=True)
        f(wf, t, 11, f'=IF({isn(f"I{t}", f"J{t}")},I{t}+J{t},"")',
          (landed_x + b["freight"]) if None not in (landed_x, b["freight"]) else None, F0)
        heads(wf, r + 3, ["Date", "MT priced", f"CBOT that day {unit}", f"CBOT that day vs our fixing {unit}",
                          "USD/MT vs our fixing", "Lots priced vs our fixing USD", "Lots priced vs our fixing EGP",
                          "Local excl. transport", "Local − landed EGP/MT", "Local spread EGP",
                          "That day as a pricing point", "Market FX", "Market FX vs contract FX", "FX effect EGP/MT"])
        d0 = r + 4
        for i, d in enumerate(days):
            q = d0 + i
            diff = _sub(d["cbot"], fix)
            usd_mt = _mul(diff, b["factor"])
            usd = _mul(usd_mt, d["mt"])
            spread = _sub(d["local_excl"], landed_x)
            dfx = _sub(d["fx"], b["fx"])
            put(wf, q, 1, d["date"], DF, inp=True); put(wf, q, 2, d["mt"], F0); put(wf, q, 3, d["cbot"], F2, inp=True)
            f(wf, q, 4, f'=IF({isn(f"C{q}", f"$A${t}")},C{q}-$A${t},"")', diff, S2)
            f(wf, q, 5, f'=IF(ISNUMBER(D{q}),D{q}*$C${t},"")', usd_mt, S2)
            f(wf, q, 6, f'=IF({isn(f"E{q}", f"B{q}")},E{q}*B{q},"")', usd, S0)
            f(wf, q, 7, f'=IF(ISNUMBER(F{q}),F{q}*$E${t},"")', _mul(usd, b["fx"]), S0)
            put(wf, q, 8, d["local_excl"], F0, inp=True)
            f(wf, q, 9, f'=IF({isn(f"H{q}", f"$I${t}")},H{q}-$I${t},"")', spread, S0)
            f(wf, q, 10, f'=IF({isn(f"I{q}", f"B{q}")},I{q}*B{q},"")', _mul(spread, d["mt"]), S0)
            d["_diff"] = diff                 # the pricing-point words are written once the window is known
            put(wf, q, 12, d["fx"], F4, inp=True)
            f(wf, q, 13, f'=IF({isn(f"L{q}", f"$E${t}")},L{q}-$E${t},"")', dfx, FXD)
            f(wf, q, 14, f'=IF({isn(f"M{q}", f"$D${t}")},M{q}*$D${t},"")', _mul(dfx, b["cif"]), S0)
        d1 = d0 + len(days) - 1
        tr = d1 + 1
        wavg = lambda k: (sum((d[k] or 0) * (d["mt"] or 0) for d in days if d[k] is not None)
                          / sum(d["mt"] or 0 for d in days if d[k] is not None)) if any(d[k] is not None and d["mt"] for d in days) else None
        c_avg, l_avg = (wavg("cbot"), wavg("local_excl")) if mt_tot else (None, None)
        diff_t = _sub(c_avg, fix)
        usd_t = sum(_mul(_mul(_sub(d["cbot"], fix), b["factor"]), d["mt"]) or 0 for d in days)
        spread_t = sum(_mul(_sub(d["local_excl"], landed_x), d["mt"]) or 0 for d in days)
        put(wf, tr, 1, "Total — lots priced", bold=True)
        f(wf, tr, 2, f"=SUM(B{d0}:B{d1})", mt_tot, F0, bold=True)
        f(wf, tr, 3, f'=IF(B{tr}<>0,SUMPRODUCT(B{d0}:B{d1},C{d0}:C{d1})/B{tr},"")', c_avg, F2, bold=True)
        f(wf, tr, 4, f'=IF({isn(f"C{tr}", f"$A${t}")},C{tr}-$A${t},"")', diff_t, S2, bold=True)
        f(wf, tr, 5, f'=IF(B{tr}<>0,F{tr}/B{tr},"")', usd_t / mt_tot if mt_tot else None, S2, bold=True)
        f(wf, tr, 6, f"=SUM(F{d0}:F{d1})", usd_t, S0, bold=True)
        f(wf, tr, 7, f"=SUM(G{d0}:G{d1})", _mul(usd_t, b["fx"]), S0, bold=True)
        f(wf, tr, 8, f'=IF(B{tr}<>0,SUMPRODUCT(B{d0}:B{d1},H{d0}:H{d1})/B{tr},"")', l_avg, F0, bold=True)
        f(wf, tr, 9, f'=IF(B{tr}<>0,J{tr}/B{tr},"")', spread_t / mt_tot if mt_tot else None, S0, bold=True)
        f(wf, tr, 10, f"=SUM(J{d0}:J{d1})", spread_t, S0, bold=True)
        f(wf, tr, 11, day_f(f"D{tr}"), day_point(diff_t, band), bold=True, align="center")
        for c in range(1, 15):
            wf.cell(tr, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
            wf.cell(tr, c).font = Font(bold=True)

        # the receiving-date row, and the window: trading days from it up to the window end date
        rr, r_diff, r_usd, r_mt, r_spread, ri = None, None, None, None, None, None
        if rv:
            ri = next((i for i, d in enumerate(days) if d["date"] == _d(rv["date"])), None)
        if ri is not None:
            rr = d0 + ri
            r_mt = mt_tot if n_blocks.get(b["contract_id"], 1) > 1 and mt_tot else (b["qty_mt"] or mt_tot)
            r_diff = _sub(days[ri]["cbot"], fix)
            r_usd = _mul(_mul(r_diff, b["factor"]), r_mt)
            r_spread = _sub(days[ri]["local_excl"], landed_x)
            wf.cell(rr, 1).number_format = RECV_FMT
            wf.cell(rr, 1).font = Font(bold=True)
            for c in range(1, 15):
                wf.cell(rr, c).fill = PatternFill("solid", fgColor=RECV_FILL)
        a_i = next((i for i, d in enumerate(days) if i >= (ri or 0) and d["trading"]), ri or 0)
        a0 = d0 + a_i
        win = [d for d in days[a_i:] if d["date"] <= w_end]
        cbs = [d["cbot"] for d in win if d["cbot"] is not None]
        fxs = [d["fx"] for d in win if d["fx"] is not None]
        RA, RC, RL = f"A{a0}:A{d1}", f"C{a0}:C{d1}", f"L{a0}:L{d1}"
        inwin = f'COUNTIFS({RA},"<="&{WE})'
        wr, lo, hi, pc = tr + 1, tr + 2, tr + 3, tr + 4
        labels = {wr: "Avg CBOT, receiving date → window end", lo: "Lowest in window (CBOT · FX)",
                  hi: "Highest in window (CBOT · FX)", pc: "Trading days cheaper than our fixing"}
        for row_, text in labels.items():
            wf.merge_cells(start_row=row_, start_column=1, end_row=row_, end_column=2)
            put(wf, row_, 1, text, italic=True, color=GREY, wrap=True)
            wf.merge_cells(start_row=row_, start_column=8, end_row=row_, end_column=10)
        wf.row_dimensions[wr].height = 30
        wf.row_dimensions[pc].height = 28.35
        w_avg = sum(cbs) / len(cbs) if cbs else None
        wd = _sub(w_avg, fix)
        f(wf, wr, 3, f'=IFERROR(AVERAGEIFS({RC},{RA},"<="&{WE}),"")', w_avg, F2)
        f(wf, wr, 4, f'=IF({isn(f"C{wr}", f"$A${t}")},C{wr}-$A${t},"")', wd, S2)
        f(wf, wr, 5, f'=IF(ISNUMBER(D{wr}),D{wr}*$C${t},"")', _mul(wd, b["factor"]), S2)
        f(wf, wr, 6, f'=IF(ISNUMBER(E{wr}),E{wr}*B{tr},"")', _mul(_mul(wd, b["factor"]), mt_tot), S0)
        f(wf, wr, 7, f'=IF(ISNUMBER(F{wr}),F{wr}*$E${t},"")', _mul(_mul(_mul(wd, b["factor"]), mt_tot), b["fx"]), S0)
        f(wf, wr, 8, f'=IF({inwin}>0,TEXT(A{a0},"yyyy-mm-dd")&" → "&TEXT(MIN({WE},MAX({RA})),"yyyy-mm-dd")&" ("&{inwin}&" trading days)","")',
          (f"{win[0]['date'].isoformat()} → {min(w_end, days[-1]['date']).isoformat()} ({len(win)} trading days)" if win else None),
          italic=True, color=GREY, align="center")
        f(wf, wr, 11, f'=IF(ISNUMBER(D{wr}),IF(D{wr}>={BAND},"We fixed below the average",IF(D{wr}<=-{BAND},'
                      f'"We fixed above the average","In line with the average")),"")', our_fixing(wd, band), bold=True, align="center")
        put(wf, lo, 11, "Best day to price" if win else None, align="center")
        put(wf, hi, 11, "Dearest day" if win else None, align="center")
        # each day as a pricing point: the lowest and the highest of the window are named
        c_lo, c_hi = (min(cbs), max(cbs)) if (cbs and win) else (None, None)
        for i, d in enumerate(days):
            q = d0 + i
            inw = i >= a_i and d["date"] <= w_end and d["cbot"] is not None
            tag = LOW_TAG if (inw and d["cbot"] == c_lo) else HIGH_TAG if (inw and d["cbot"] == c_hi) else ""
            f(wf, q, 11, f'=IF(ISNUMBER(D{q}),IF(AND(A{q}>=$A${a0},A{q}<={WE},C{q}=$C${lo}),"{LOW_TAG}",'
                         f'IF(AND(A{q}>=$A${a0},A{q}<={WE},C{q}=$C${hi}),"{HIGH_TAG}",{day_f(f"D{q}")[1:]})),"")',
              day_point(d["_diff"], band, tag) if d["_diff"] is not None else "", align="center")
        fx_avg = sum(fxs) / len(fxs) if fxs else None
        f(wf, wr, 12, f'=IFERROR(AVERAGEIFS({RL},{RA},"<="&{WE}),"")', fx_avg, F4)
        for row_, fn, vals_c, vals_f in ((lo, "MINIFS", min(cbs) if cbs else None, min(fxs) if fxs else None),
                                         (hi, "MAXIFS", max(cbs) if cbs else None, max(fxs) if fxs else None)):
            f(wf, row_, 3, f'=IF({inwin}>0,_xlfn.{fn}({RC},{RA},"<="&{WE}),"")', vals_c if win else None, F2)
            f(wf, row_, 4, f'=IF({isn(f"C{row_}", f"$A${t}")},C{row_}-$A${t},"")', _sub(vals_c, fix) if win else None, S2)
            on = next((d["date"] for d in days[a_i:] if d["cbot"] == vals_c), None) if (win and vals_c is not None) else None
            f(wf, row_, 8, f'=IF(ISNUMBER(C{row_}),"CBOT on "&TEXT(INDEX({RA},MATCH(C{row_},{RC},0)),"yyyy-mm-dd"),"")',
              f"CBOT on {on.isoformat()}" if on else None, italic=True, color=GREY, align="center")
            f(wf, row_, 12, f'=IF({inwin}>0,_xlfn.{fn}({RL},{RA},"<="&{WE}),"")', (vals_f if fxs else 0) if win else None, F4)
        for row_ in (wr, lo, hi):
            lv = {wr: fx_avg, lo: (min(fxs) if fxs else 0) if win else None, hi: (max(fxs) if fxs else 0) if win else None}[row_]
            f(wf, row_, 13, f'=IF({isn(f"L{row_}", f"$E${t}")},L{row_}-$E${t},"")', _sub(lv, b["fx"]), FXD)
            f(wf, row_, 14, f'=IF({isn(f"M{row_}", f"$D${t}")},M{row_}*$D${t},"")', _mul(_sub(lv, b["fx"]), b["cif"]), S0)
        f(wf, pc, 3, f'=IF({inwin}>0,COUNTIFS({RC},"<"&$A${t},{RA},"<="&{WE})/{inwin},"")',
          (sum(1 for d in win if d["cbot"] is not None and fix is not None and d["cbot"] < fix) / len(win)) if win else None, "0%")
        put(wf, pc, 8, "CBOT below our fixing · 0% = we fixed at the low", italic=True, color=GREY, align="center")
        f(wf, pc, 12, f'=IF({inwin}>0,COUNTIFS({RL},"<"&$E${t},{RA},"<="&{WE})/{inwin},"")',
          (sum(1 for d in win if d["fx"] is not None and b["fx"] is not None and d["fx"] < b["fx"]) / len(win)) if win else None, "0%")
        wf.merge_cells(start_row=pc, start_column=13, end_row=pc, end_column=14)
        put(wf, pc, 13, "← days market FX < ours", italic=True, color=GREY, align="center")
        # a buyer's colours: a day below our fixing is green, above it red; the summary rows stay plain
        signs_inv(wf, f"D{d0}:G{tr}"); signs(wf, f"I{d0}:J{tr}"); signs_inv(wf, f"M{d0}:N{d1}")
        kr = f"K{d0}:K{hi}"
        bold_g, bold_r = Font(color=GREEN, bold=True), Font(color=RED, bold=True)
        for test, font in ((f'OR(LEFT($K{d0},6)="Lowest",LEFT($K{d0},8)="Best day",LEFT($K{d0},14)="We fixed below")', bold_g),
                           (f'OR(LEFT($K{d0},7)="Highest",LEFT($K{d0},7)="Dearest",LEFT($K{d0},14)="We fixed above")', bold_r),
                           (f'LEFT($K{d0},7)="Cheaper"', Font(color=GREEN)), (f'LEFT($K{d0},6)="Dearer"', Font(color=RED))):
            wf.conditional_formatting.add(kr, FormulaRule(formula=[test], font=font, stopIfTrue=True))
        cr = f"C{a0}:C{d1}"
        wf.conditional_formatting.add(cr, FormulaRule(formula=[f"AND($A{a0}<={WE},C{a0}=$C${lo})"], font=bold_g,
                                                      fill=PatternFill("solid", bgColor="C6EFCE", fgColor="C6EFCE")))
        wf.conditional_formatting.add(cr, FormulaRule(formula=[f"AND($A{a0}<={WE},C{a0}=$C${hi})"], font=bold_r,
                                                      fill=PatternFill("solid", bgColor="FFC7CE", fgColor="FFC7CE")))
        refs_fixed.append({"b": b, "t": t, "d0": d0, "d1": d1, "tr": tr, "mt": mt_tot, "c_avg": c_avg, "diff": diff_t,
                           "usd": usd_t, "fix": fix, "rr": rr, "rv": rv, "r_diff": r_diff, "r_usd": r_usd, "r_mt": r_mt,
                           "r_spread": r_spread, "r_cbot": days[ri]["cbot"] if ri is not None else None,
                           "first": b["days"][0]["date"] if b["days"] else None,
                           "last": b["days"][-1]["date"] if b["days"] else None,
                           "wr": wr, "lo": lo, "hi": hi, "pc": pc,
                           "w": {"avg": w_avg, "diff": wd, "usd": _mul(_mul(wd, b["factor"]), mt_tot),
                                 "lo": min(cbs) if (cbs and win) else None, "hi": max(cbs) if (cbs and win) else None,
                                 "pct": (sum(1 for d in win if d["cbot"] is not None and fix is not None and d["cbot"] < fix) / len(win)) if win else None,
                                 "fx": fx_avg, "dfx": _sub(fx_avg, b["fx"]), "fx_egp": _mul(_sub(fx_avg, b["fx"]), b["cif"])}})
        r = pc + 2
    if not fixed:
        put(wf, 4, 1, f"No fixed {base} contract has consumption yet.", italic=True, color=GREY)

    # ── Not fixed consumption ──
    wu = sheet("Not fixed consumption", f"{base} — contracts not fixed yet (indicative)",
               "Not realised: the contract has no fixed CBOT yet, so each day is compared with the latest CBOT. "
               "MT = the lots priced on that date. GREEN = that day's CBOT was below the latest CBOT (a cheaper day to "
               "price than now), RED = above it (a dearer day). Local and "
               "landed cost exclude inland transport. Days run from the receiving date (green) to the last pricing day "
               "(today while open). Market FX = the day's market rate (non-trading days use the latest earlier rate). "
               "FX effect = (market FX − contract FX) × CIF used ($/MT): GREEN = the market FX was below our contract FX "
               "(cheaper), RED = above it.",
               [20, 9, 11, 11, 10, 12, 12, 11, 13, 12, 13, 11.7, 14.1, 12])
    refs_unfixed = []
    r = 4
    for b in unfixed:
        rv = recv_of(b["contract_id"])
        days = merge_window(b["days"], rv, carry=("cif_used",))
        if not b["days"] and b.get("seed_cif") is not None:
            for d in days:
                d["cif_used"] = b["seed_cif"]
        lots = lots_by_day((rc.get(b["contract_id"]) or {}).get("lots"))
        for d in days:
            d["mt"] = lots.get(d["date"])
        mt_tot = sum(d["mt"] or 0 for d in days)
        bar(wu, r, f"{b['contract']}  ·  {b['supplier']}  ·  {b['commodity']}  ·  {money(b['qty_mt'])} MT  ·  "
                   f"{b['futures']}  ·  not fixed yet"
                   + (f"  ·  vessel {vessel_of(b['contract_id'])}" if vessel_of(b["contract_id"]) else "")
                   + status_text(rv, b["open"]), 11)
        heads(wu, r + 1, [f"Premium {unit}", "Factor to $/MT", f"Latest CBOT {unit}", "FX (contract)", "Discharge",
                          "Clearance", "Inland freight", "Latest CBOT date", "", "", ""])
        t = r + 2
        put(wu, t, 1, b["premium"], F2, inp=True); put(wu, t, 2, b["factor"], F4, inp=True)
        put(wu, t, 3, b["latest"], F2, inp=True, bold=True); put(wu, t, 4, b["fx"], F4, inp=True)
        put(wu, t, 5, b["discharge"], F0, inp=True); put(wu, t, 6, b["clearance"], F0, inp=True)
        put(wu, t, 7, b["freight"], F0, inp=True)
        put(wu, t, 8, (b["latest_date"] + (" · live" if b["latest_live"] else "")).strip(" ·"))
        heads(wu, r + 3, ["Date", "MT priced", f"CBOT that day {unit}",
                          f"CBOT that day vs latest {unit}", "USD/MT vs latest", "Lots priced vs latest USD",
                          "Lots priced vs latest EGP", "CIF used $/MT", "Landed excl. transport",
                          "Local excl. transport", "Local − landed EGP/MT", "Market FX", "Market FX vs contract FX",
                          "FX effect EGP/MT"])
        d0 = r + 4
        landed = lambda d: (d["cif_used"] * b["fx"] + (b["discharge"] or 0) + (b["clearance"] or 0)
                            if None not in (d["cif_used"], b["fx"]) else None)
        for i, d in enumerate(days):
            q = d0 + i
            diff = _sub(d["cbot"], b["latest"])
            usd_mt = _mul(diff, b["factor"])
            usd = _mul(usd_mt, d["mt"])
            put(wu, q, 1, d["date"], DF, inp=True); put(wu, q, 2, d["mt"], F0); put(wu, q, 3, d["cbot"], F2, inp=True)
            f(wu, q, 4, f'=IF({isn(f"C{q}", f"$C${t}")},C{q}-$C${t},"")', diff, S2)
            f(wu, q, 5, f'=IF(ISNUMBER(D{q}),D{q}*$B${t},"")', usd_mt, S2)
            f(wu, q, 6, f'=IF({isn(f"E{q}", f"B{q}")},E{q}*B{q},"")', usd, S0)
            f(wu, q, 7, f'=IF(ISNUMBER(F{q}),F{q}*$D${t},"")', _mul(usd, b["fx"]), S0)
            put(wu, q, 8, d["cif_used"], F2, inp=True)
            f(wu, q, 9, f'=IF({isn(f"H{q}", f"$D${t}")},H{q}*$D${t}+$E${t}+$F${t},"")', landed(d), F0)
            put(wu, q, 10, d["local_excl"], F0, inp=True)
            f(wu, q, 11, f'=IF({isn(f"J{q}", f"I{q}")},J{q}-I{q},"")', _sub(d["local_excl"], landed(d)), S0)
            mfx = d.get("mfx")
            put(wu, q, 12, mfx, F4, inp=True)
            f(wu, q, 13, f'=IF({isn(f"L{q}", f"$D${t}")},L{q}-$D${t},"")', _sub(mfx, b["fx"]), FXD)
            f(wu, q, 14, f'=IF({isn(f"M{q}", f"H{q}")},M{q}*H{q},"")', _mul(_sub(mfx, b["fx"]), d["cif_used"]), S0)
        d1 = d0 + len(days) - 1
        tr = d1 + 1
        wavg = lambda vals: (sum(v * (d["mt"] or 0) for v, d in zip(vals, days) if v is not None)
                             / sum(d["mt"] or 0 for v, d in zip(vals, days) if v is not None)) \
            if any(v is not None and d["mt"] for v, d in zip(vals, days)) else None
        c_avg = wavg([d["cbot"] for d in days])
        diff_t = _sub(c_avg, b["latest"])
        b_first, b_last = (b["days"][0]["date"], b["days"][-1]["date"]) if b["days"] else (None, None)
        usd_t = sum(_mul(_mul(_sub(d["cbot"], b["latest"]), b["factor"]), d["mt"]) or 0 for d in days)
        put(wu, tr, 1, "Total — lots priced", bold=True)
        f(wu, tr, 2, f"=SUM(B{d0}:B{d1})", mt_tot, F0, bold=True)
        f(wu, tr, 3, f'=IF(B{tr}<>0,SUMPRODUCT(B{d0}:B{d1},C{d0}:C{d1})/B{tr},"")', c_avg, F2, bold=True)
        f(wu, tr, 4, f'=IF({isn(f"C{tr}", f"$C${t}")},C{tr}-$C${t},"")', diff_t, S2, bold=True)
        f(wu, tr, 5, f'=IF(B{tr}<>0,F{tr}/B{tr},"")', usd_t / mt_tot if mt_tot else None, S2, bold=True)
        f(wu, tr, 6, f"=SUM(F{d0}:F{d1})", usd_t, S0, bold=True)
        f(wu, tr, 7, f"=SUM(G{d0}:G{d1})", _mul(usd_t, b["fx"]), S0, bold=True)
        for col, vals in ((8, [d["cif_used"] for d in days]), (9, [landed(d) for d in days]), (10, [d["local_excl"] for d in days])):
            cl = L(col)
            f(wu, tr, col, f'=IF(B{tr}<>0,SUMPRODUCT(B{d0}:B{d1},{cl}{d0}:{cl}{d1})/B{tr},"")', wavg(vals),
              F2 if col == 8 else F0, bold=True)
        f(wu, tr, 11, f'=IF({isn(f"J{tr}", f"I{tr}")},J{tr}-I{tr},"")',
          _sub(wavg([d["local_excl"] for d in days]), wavg([landed(d) for d in days])), S0, bold=True)
        l_t, h_t = wavg([d.get("mfx") for d in days]), wavg([d["cif_used"] for d in days])
        f(wu, tr, 12, f'=IF(B{tr}>0,SUMPRODUCT(B{d0}:B{d1},L{d0}:L{d1})/B{tr},"")', l_t, F4, bold=True)
        f(wu, tr, 13, f'=IF(ISNUMBER(L{tr}),L{tr}-$D${t},"")', _sub(l_t, b["fx"]), FXD, bold=True)
        f(wu, tr, 14, f'=IF({isn(f"M{tr}", f"H{tr}")},M{tr}*H{tr},"")', _mul(_sub(l_t, b["fx"]), h_t), S0, bold=True)
        for c in range(1, 15):
            wu.cell(tr, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
        rr, r_diff, r_usd, r_mt, r_spread, ri = None, None, None, None, None, None
        if rv:
            ri = next((i for i, d in enumerate(days) if d["date"] == _d(rv["date"])), None)
        if ri is not None:
            rr = d0 + ri
            r_mt = mt_tot if n_blocks.get(b["contract_id"], 1) > 1 else (b["qty_mt"] or mt_tot)
            r_diff = _sub(days[ri]["cbot"], b["latest"])
            r_usd = _mul(_mul(r_diff, b["factor"]), r_mt)
            r_spread = _sub(days[ri]["local_excl"], landed(days[ri]))
            wu.cell(rr, 1).number_format = RECV_FMT
            wu.cell(rr, 1).font = Font(bold=True)
            for c in range(1, 15):
                wu.cell(rr, c).fill = PatternFill("solid", fgColor=RECV_FILL)
        wr = tr
        if ri is not None and len(days) - ri > 1:
            wr = tr + 1
            cbs = [d["cbot"] for d in days[ri:] if d["cbot"] is not None]
            w_avg = sum(cbs) / len(cbs) if cbs else None
            wd = _sub(w_avg, b["latest"])
            wu.merge_cells(start_row=wr, start_column=1, end_row=wr, end_column=2)
            put(wu, wr, 1, "Avg CBOT, receiving date → last pricing day", italic=True, color=GREY, wrap=True)
            wu.row_dimensions[wr].height = 30
            f(wu, wr, 3, f'=IF(COUNT(C{rr}:C{d1})>0,AVERAGE(C{rr}:C{d1}),"")', w_avg, F2)
            f(wu, wr, 4, f'=IF({isn(f"C{wr}", f"$C${t}")},C{wr}-$C${t},"")', wd, S2)
            f(wu, wr, 5, f'=IF(ISNUMBER(D{wr}),D{wr}*$B${t},"")', _mul(wd, b["factor"]), S2)
            f(wu, wr, 6, f'=IF(ISNUMBER(E{wr}),E{wr}*B{tr},"")', _mul(_mul(wd, b["factor"]), mt_tot), S0)
            f(wu, wr, 7, f'=IF(ISNUMBER(F{wr}),F{wr}*$D${t},"")', _mul(_mul(_mul(wd, b["factor"]), mt_tot), b["fx"]), S0)
            wu.merge_cells(start_row=wr, start_column=8, end_row=wr, end_column=10)
            put(wu, wr, 8, f"{days[ri]['date'].isoformat()} → {days[-1]['date'].isoformat()} ({len(cbs)} days)",
                italic=True, color=GREY, align="center")
            fxs = [d.get("mfx") for d in days[ri:] if d.get("mfx") is not None]
            l_w = sum(fxs) / len(fxs) if fxs else None
            f(wu, wr, 12, f'=IF(COUNT(L{rr}:L{d1})>0,AVERAGE(L{rr}:L{d1}),"")', l_w, F4)
            f(wu, wr, 13, f'=IF(ISNUMBER(L{wr}),L{wr}-$D${t},"")', _sub(l_w, b["fx"]), FXD)
            f(wu, wr, 14, f'=IF({isn(f"M{wr}", f"H{rr}")},M{wr}*H{rr},"")', _mul(_sub(l_w, b["fx"]), days[ri]["cif_used"]), S0)
        signs_inv(wu, f"D{d0}:G{tr}"); signs(wu, f"K{d0}:K{tr}"); signs_inv(wu, f"M{d0}:N{d1}")
        refs_unfixed.append({"b": b, "t": t, "d0": d0, "d1": d1, "tr": tr, "mt": mt_tot, "c_avg": c_avg, "diff": diff_t,
                             "usd": usd_t, "rr": rr, "rv": rv, "r_diff": r_diff, "r_usd": r_usd, "r_mt": r_mt,
                             "r_spread": r_spread, "r_cbot": days[ri]["cbot"] if ri is not None else None,
                             "first": b_first, "last": b_last})
        r = wr + 2
    if not unfixed:
        put(wu, 4, 1, f"No tonnes were consumed from a {base} contract that is not fixed yet.", italic=True, color=GREY)
    wu.freeze_panes = "A4"

    # ── Open contracts: CBOT and FX from a few trading days before the contract's date ──
    wo = sheet("Open contracts", f"{base} — open contracts: CBOT and FX since {lead} trading days before the contract date",
               f"Day 0 = the receiving date (for a contract not received yet: the day it was entered in the system); the {lead} "
               "grey rows above it are the trading days before. Our price and Sav/MT use today's contract terms on each "
               "day's CBOT and FX, excluding inland transport. A rise in CBOT or FX is RED (dearer for us), a fall GREEN. "
               "Positive Sav/MT = cheaper than local.",
               [12, 8, 10, 10, 11, 10, 10, 11, 10, 13, 13, 12])
    refs_open = []
    r = 4
    for tr_ in opens:
        days = tr_.get("days") or []
        if not days:
            continue
        day0 = _d(tr_.get("day0"))
        i0 = next((i for i, d in enumerate(days) if _d(d["date"]) and day0 and _d(d["date"]) >= day0), 0)
        fx_txt = tr_.get("fx_basis") or ("Form 4" if tr_.get("fixed_fx") is not None else "Market FX of the day")
        bar(wo, r, f"{tr_.get('contract')}  ·  {tr_.get('supplier') or ''}  ·  {money(_n(tr_.get('mt')))} MT  ·  "
                   f"{tr_.get('pricing') or ''}  ·  FX: {fx_txt}"
                   + (f"  ·  vessel {tr_.get('vessel')}" if tr_.get("vessel") else "")
                   + (f"  ·  {receiving_text(tr_.get('received'), (rc.get(tr_.get('contract_id')) or {}).get('receiving_end'))}"
                      if tr_.get("received")
                      else f"  ·  not received yet (entered {tr_.get('entered') or '—'})"), 12)
        heads(wo, r + 1, [f"Premium {unit}", "Factor to $/MT", "Fixed CIF $/MT", "Form 4 FX", "Discharge", "Clearance",
                          "Other fees", "MT", "Day 0", f"CBOT on day 0 {unit}", "Market FX on day 0", ""])
        t = r + 2
        d0 = r + 4
        z = d0 + i0
        prem, fac, fcif, ffx = (_n(tr_.get(k)) for k in ("premium", "factor", "fixed_cif", "fixed_fx"))
        disc, clr, oth, mt = (_n(tr_.get(k)) for k in ("discharge", "clearance", "other_fee", "mt"))
        oth = None if oth is not None and abs(oth) < 0.005 else oth
        put(wo, t, 1, prem, F2, inp=True); put(wo, t, 2, fac, F4, inp=True); put(wo, t, 3, fcif, F2, inp=True)
        put(wo, t, 4, ffx, F4, inp=True); put(wo, t, 5, disc, F0, inp=True); put(wo, t, 6, clr, F0, inp=True)
        put(wo, t, 7, oth, F0, inp=True); put(wo, t, 8, mt, F0, inp=True)
        f(wo, t, 9, f"=A{z}", _d(days[i0]["date"]), DF, bold=True)
        f(wo, t, 10, f'=IF(ISNUMBER(C{z}),C{z},"")', _n(days[i0].get("cbot")), F2, bold=True)
        f(wo, t, 11, f'=IF(ISNUMBER(F{z}),F{z},"")', _n(days[i0].get("market_fx")), F4, bold=True)
        heads(wo, r + 3, ["Date", "Days from day 0", f"CBOT {unit}", "Δ CBOT vs prior day", "Δ CBOT since day 0",
                          "Market FX", "Δ FX vs prior day", "Δ FX since day 0", "CIF $/MT", "Our price excl. transport",
                          "Local excl. transport", "Sav/MT excl. transport"])
        vals = []
        for i, d in enumerate(days):
            q, p = d0 + i, d0 + i - 1
            date, cb, mfx, loc = _d(d["date"]), _n(d.get("cbot")), _n(d.get("market_fx")), _n(d.get("local_excl"))
            pv = vals[-1] if vals else {}
            cif = fcif if fcif is not None else (((cb + prem) * fac) if None not in (cb, prem, fac) else None)
            fx = ffx if ffx is not None else mfx
            own = (cif * fx + (disc or 0) + (clr or 0) + (oth or 0)) if None not in (cif, fx) else None
            v = {"cbot": cb, "fx": mfx, "own": own, "loc": loc, "sav": _sub(loc, own)}
            vals.append(v)
            fill = LEAD_FILL if i < i0 else DAY0_FILL if i == i0 else None
            put(wo, q, 1, date, DF, inp=fill is None, fill=fill, bold=i == i0)
            f(wo, q, 2, f"=A{q}-$I${t}", (date - _d(days[i0]["date"])).days if date else None, "0", fill=fill)
            put(wo, q, 3, cb, F2, inp=True); put(wo, q, 6, mfx, F4, inp=True); put(wo, q, 11, loc, F0, inp=True)
            if i:
                f(wo, q, 4, f'=IF({isn(f"C{q}", f"C{p}")},C{q}-C{p},"")', _sub(cb, pv.get("cbot")), S2)
                f(wo, q, 7, f'=IF({isn(f"F{q}", f"F{p}")},F{q}-F{p},"")', _sub(mfx, pv.get("fx")), "[>=0.0005]+0.000;[<=-0.0005]-0.000;0.000")
            f(wo, q, 5, f'=IF({isn(f"C{q}", f"$J${t}")},C{q}-$J${t},"")', _sub(cb, _n(days[i0].get("cbot"))), S2)
            f(wo, q, 8, f'=IF({isn(f"F{q}", f"$K${t}")},F{q}-$K${t},"")', _sub(mfx, _n(days[i0].get("market_fx"))),
              "[>=0.0005]+0.000;[<=-0.0005]-0.000;0.000")
            f(wo, q, 9, f'=IF(ISNUMBER($C${t}),$C${t},IF({isn(f"C{q}", f"$A${t}", f"$B${t}")},(C{q}+$A${t})*$B${t},""))', cif, F2)
            f(wo, q, 10, f'=IF(ISNUMBER(I{q}),IF(ISNUMBER($D${t}),I{q}*$D${t}+$E${t}+$F${t}+$G${t},'
                         f'IF(ISNUMBER(F{q}),I{q}*F{q}+$E${t}+$F${t}+$G${t},"")),"")', own, F0)
            f(wo, q, 12, f'=IF({isn(f"K{q}", f"J{q}")},K{q}-J{q},"")', v["sav"], S0)
            if i < i0:
                for c in range(1, 13):
                    wo.cell(q, c).fill = PatternFill("solid", fgColor=LEAD_FILL)
        d1 = d0 + len(days) - 1
        tr = d1 + 1
        last, zero = vals[-1], vals[i0]
        put(wo, tr, 1, "Since day 0", bold=True)
        f(wo, tr, 5, f'=IF({isn(f"C{d1}", f"$J${t}")},C{d1}-$J${t},"")', _sub(last["cbot"], zero["cbot"]), S2, bold=True)
        f(wo, tr, 8, f'=IF({isn(f"F{d1}", f"$K${t}")},F{d1}-$K${t},"")', _sub(last["fx"], zero["fx"]),
          "[>=0.0005]+0.000;[<=-0.0005]-0.000;0.000", bold=True)
        for col, k in ((10, "own"), (11, "loc"), (12, "sav")):
            cl = L(col)
            f(wo, tr, col, f'=IF({isn(f"{cl}{d1}", f"{cl}{z}")},{cl}{d1}-{cl}{z},"")', _sub(last[k], zero[k]), S0, bold=True)
        for c in range(1, 13):
            wo.cell(tr, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
        signs_inv(wo, f"D{d0}:E{tr}"); signs_inv(wo, f"G{d0}:H{tr}"); signs(wo, f"L{d0}:L{tr}")
        signs_inv(wo, f"J{tr}:J{tr}")
        refs_open.append({"t": tr_, "top": t, "d0": d0, "d1": d1, "z": z, "tr": tr, "vals": vals, "i0": i0})
        r = tr + 2
    if not refs_open:
        put(wo, 4, 1, f"No open {base} contract.", italic=True, color=GREY)
    wo.freeze_panes = "A4"

    # ── Receiving date: one row per contract ──
    def put_consumption(row_, cd, cid_=None):
        """Columns R:T — the contract's first and last day on the app's FIFO walk; projected days in italics."""
        if not cd:
            put(wr_, row_, 18, "—", align="center", color=GREY); put(wr_, row_, 19, "—", align="center", color=GREY)
            put(wr_, row_, 20, "not on the FIFO walk", italic=True, color=GREY)
            return
        for col_, key, proj in ((18, "first", "first_projected"), (19, "last", "last_projected")):
            v_ = _d(cd.get(key))
            put(wr_, row_, col_, v_ if v_ else "beyond the projection", DF if v_ else None, align="center",
                italic=bool(cd.get(proj)) or not v_, color=GREY if (cd.get(proj) or not v_) else None)
        used, qty_ = cd.get("used_mt") or 0.0, cd.get("qty")
        if cd.get("finished") and not cd.get("last_projected"):
            st = "Fully consumed"
        elif cd.get("first_projected"):
            st = "Not started — projected"
        else:
            st = f"Consuming — {used:,.0f} of {qty_:,.0f} MT used (rest projected)" if qty_ else "Consuming"
        recv_ = str((rc.get(cid_) or {}).get("date") or "")[:10] if cid_ else ""
        if cd.get("fifo_from") and recv_ and cd["fifo_from"] != recv_:
            st += f" · check: FIFO counts it from its delivery date {cd['fifo_from']}"
        put(wr_, row_, 20, st, italic=st != "Fully consumed",
            color=RED if "check:" in st else None)

    heads(wr_, 4, ["Contract", "Vessel", "Shipment", "Receiving date", "MT", "Pricing", f"Fixed / latest CBOT {unit}",
                   "Factor to $/MT", "FX (contract)", f"CBOT on receiving date {unit}", f"Market − our fixing {unit}", "USD/MT",
                   "USD", "EGP", "Local − landed EGP/MT", "In words", "Receiving end",
                   "Consumption start (FIFO)", "Consumption end (FIFO)", "Consumption (FIFO) — status"])
    lines = []
    for kind, refs, sh in (("Fixed", refs_fixed, "Fixed consumption"), ("Not fixed", refs_unfixed, "Not fixed consumption")):
        for x in refs:
            if x.get("rr"):
                lines.append((x["rv"]["date"], kind, sh, x))
    seen = {x["b"]["contract_id"] for _d0, _k, _s, x in lines}
    for x in refs_open:
        cid = x["t"].get("contract_id")
        if cid not in seen and x["t"].get("received"):
            lines.append((x["t"]["received"], "Not fixed", "Open contracts", x))
            seen.add(cid)
    lines.sort(key=lambda z: z[0], reverse=True)
    recv_rows, recv_values, open_rows = {}, {}, []
    row = 5
    for date, kind, sh, x in lines:
        q = f"'{sh}'!"
        if sh == "Open contracts":
            t_, v, top, d1, z = x["t"], x["vals"], x["top"], x["d1"], x["z"]
            cid, fac = t_.get("contract_id"), _n(t_.get("factor"))
            fx = _n(t_.get("fixed_fx")) if _n(t_.get("fixed_fx")) is not None else v[-1]["fx"]
            diff = _sub(v[x["i0"]]["cbot"], v[-1]["cbot"])
            usd = _mul(_mul(diff, fac), _n(t_.get("mt")))
            put(wr_, row, 1, t_.get("contract"), bold=True)
            wr_.cell(row, 1).hyperlink = f"#'{sh}'!A{top - 2}"
            f(wr_, row, 4, f"={q}I{top}", _d(t_["days"][x["i0"]]["date"]), DF)
            f(wr_, row, 5, f"={q}H{top}", _n(t_.get("mt")), F0)
            f(wr_, row, 7, f'=IF(ISNUMBER({q}C{d1}),{q}C{d1},"")', v[-1]["cbot"], F2)
            f(wr_, row, 8, f"={q}B{top}", fac, F4)
            f(wr_, row, 9, f'=IF(ISNUMBER({q}D{top}),{q}D{top},{q}F{d1})', fx, F4)
            f(wr_, row, 10, f"={q}J{top}", v[x["i0"]]["cbot"], F2)
            f(wr_, row, 15, f'=IF(ISNUMBER({q}L{z}),{q}L{z},"")', v[x["i0"]]["sav"], S0)
        else:
            b, t, rr = x["b"], x["t"], x["rr"]
            cid, fac, fx = b["contract_id"], b["factor"], b["fx"]
            diff, usd = x["r_diff"], x["r_usd"]
            put(wr_, row, 1, b["contract"], bold=True)
            wr_.cell(row, 1).hyperlink = f"#'{sh}'!A{t - 2}"
            f(wr_, row, 4, f"={q}A{rr}", _d(x["rv"]["date"]), DF)
            put(wr_, row, 5, x["r_mt"], F0, inp=True)
            fixc, facc, fxc = ("A", "C", "E") if kind == "Fixed" else ("C", "B", "D")
            f(wr_, row, 7, f"={q}{fixc}{t}", x.get("fix") if kind == "Fixed" else b["latest"], F2)
            f(wr_, row, 8, f"={q}{facc}{t}", fac, F4)
            f(wr_, row, 9, f"={q}{fxc}{t}", fx, F4)
            f(wr_, row, 10, f"={q}C{rr}", x["r_cbot"], F2)
            f(wr_, row, 15, f"={q}{'I' if kind == 'Fixed' else 'K'}{rr}", x["r_spread"], S0)
        wr_.cell(row, 1).font = Font(bold=True, color="1F5FBF", underline="single")
        put(wr_, row, 2, vessel_of(cid)); put(wr_, row, 3, (rc.get(cid) or {}).get("shipment") or "")
        put(wr_, row, 6, kind, align="center")
        end_ = _d((rc.get(cid) or {}).get("receiving_end"))
        put(wr_, row, 17, end_ if end_ else "end not entered", DF if end_ else None, inp=bool(end_), align="center",
            italic=not end_, color=None if end_ else GREY)
        put_consumption(row, (rc.get(cid) or {}).get("consumption"), cid)
        recv_rows[cid] = row
        if not ((rc.get(cid) or {}).get("closed_status") or (rc.get(cid) or {}).get("closed")):
            open_rows.append((row, x["r_mt"] if sh != "Open contracts" else _n(x["t"].get("mt"))))
        recv_values[(cid, "date")] = _d(date)
        recv_values[(cid, "end")] = end_ if end_ else "end not entered"
        f(wr_, row, 11, f'=IF({isn(f"J{row}", f"G{row}")},J{row}-G{row},"")', diff, S2, bold=True)
        f(wr_, row, 12, f'=IF({isn(f"K{row}", f"H{row}")},K{row}*H{row},"")', _mul(diff, fac), S2)
        f(wr_, row, 13, f'=IF({isn(f"L{row}", f"E{row}")},L{row}*E{row},"")', usd, S0, bold=True)
        f(wr_, row, 14, f'=IF({isn(f"M{row}", f"I{row}")},M{row}*I{row},"")', _mul(usd, fx), S0)
        if kind == "Fixed":
            f(wr_, row, 16, f'=IF(ISNUMBER(K{row}),IF(K{row}>={BAND},"We fixed below the market",IF(K{row}<=-{BAND},'
                            f'"We fixed above the market","In line with the market")),"")', vs_market(diff, band), align="center")
        else:
            f(wr_, row, 16, f'=IF(ISNUMBER(K{row}),IF(K{row}>={BAND},"Cheaper to fix now (indicative)",IF(K{row}<=-{BAND},'
                            f'"Dearer to fix now (indicative)","About the same now (indicative)")),"")', fix_now(diff, band),
              align="center")
        x["_rrow"] = row
        x["_recv_usd"], x["_recv_kind"], x["_recv_mt"], x["_recv_egp"] = usd, kind, (x["r_mt"] if sh != "Open contracts" else _n(x["t"].get("mt"))), _mul(usd, fx)
        row += 1
    last = row - 1
    n_recv = len(lines)
    if lines:
        signs(wr_, f"K5:N{last}"); signs(wr_, f"O5:O{last}")
        for test, col_ in ((f'OR(LEFT($P5,14)="We fixed below",LEFT($P5,7)="Cheaper")', GREEN),
                           (f'OR(LEFT($P5,14)="We fixed above",LEFT($P5,6)="Dearer")', RED)):
            wr_.conditional_formatting.add(f"P5:P{last}", FormulaRule(formula=[test], font=Font(color=col_, bold=True)))
        row += 1
        for kind, label in (("Fixed", "Total — fixed"), ("Not fixed", "Total — not fixed (indicative)")):
            sel = [x for _a, k, _s, x in lines if k == kind]
            if not sel:
                continue
            put(wr_, row, 1, label, bold=True)
            f(wr_, row, 5, f'=SUMIF($F$5:$F${last},"{kind}",E5:E{last})', sum(x["_recv_mt"] or 0 for x in sel), F0, bold=True)
            f(wr_, row, 12, f'=IF(E{row}<>0,M{row}/E{row},"")',
              (sum(x["_recv_usd"] or 0 for x in sel) / sum(x["_recv_mt"] or 0 for x in sel)) if sum(x["_recv_mt"] or 0 for x in sel) else None, S2, bold=True)
            f(wr_, row, 13, f'=SUMIF($F$5:$F${last},"{kind}",M5:M{last})', sum(x["_recv_usd"] or 0 for x in sel), S0, bold=True)
            f(wr_, row, 14, f'=SUMIF($F$5:$F${last},"{kind}",N5:N{last})', sum(x["_recv_egp"] or 0 for x in sel), S0, bold=True)
            for c in range(1, 17):
                wr_.cell(row, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
            signs(wr_, f"L{row}:N{row}")
            row += 1
    pending = [(cid, v) for cid, v in rc.items() if not _d(v.get("date"))]
    if pending:
        row += 1
        put(wr_, row, 1, "Not received yet", bold=True, color=GREY)
        row += 1
        for cid, v in sorted(pending, key=lambda z: z[1].get("contract") or z[0]):
            put(wr_, row, 1, v.get("contract") or cid, bold=True); put(wr_, row, 2, v.get("vessel") or "")
            put(wr_, row, 3, v.get("shipment") or ""); put(wr_, row, 4, "Not received", italic=True, color=GREY)
            put(wr_, row, 5, _n(v.get("mt")), F0)
            put(wr_, row, 17, "—", align="center", color=GREY)
            put(wr_, row, 18, "—", align="center", color=GREY); put(wr_, row, 19, "—", align="center", color=GREY)
            put(wr_, row, 20, "not received: not on the FIFO walk", italic=True, color=GREY)
            recv_rows[cid], recv_values[(cid, "date")], recv_values[(cid, "end")] = row, "Not received", "—"
            if not (v.get("closed_status") or v.get("closed")):
                open_rows.append((row, _n(v.get("mt"))))
            row += 1
    if not lines and not pending:
        put(wr_, 5, 1, "No receiving dates were given.", italic=True, color=GREY)
    open_mt = None
    if open_rows:                                   # every open contract: received (fixed or not) and not received
        row += 1
        open_mt = sum(m or 0 for _r, m in open_rows)
        put(wr_, row, 1, f"Total — open contracts ({len(open_rows)})", bold=True)
        f(wr_, row, 5, "=SUM(" + ",".join(f"E{r_}" for r_, _m in open_rows) + ")", open_mt, F0, bold=True)
        put(wr_, row, 6, "received + not received", italic=True, color=GREY)
        for c in range(1, 17):
            wr_.cell(row, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
        row += 1
    basis = next((v["consumption"].get("basis") for v in rc.values() if v.get("consumption")), "")
    if basis:
        row += 1
        put(wr_, row, 1, "Consumption dates (columns R:T) come from the app's FIFO walk: " + basis +
            ". Days after today (grey, italic) are projected at the same rate; actual plant use can differ.",
            italic=True, color=GREY)
    wr_.freeze_panes = "B5"

    # ── Summary: one row per contract, read from the blocks ──
    notes = [
        "Fixed = our CBOT is fixed: the difference is the CBOT on each consumption day minus our fixed CBOT. "
        "Positive (green) = our fixing was cheaper than the market on the days the corn was used: an advantage. "
        "Negative (red) = the market was cheaper: a missed opportunity.",
        "Not fixed = consumed before fixing: compared with the latest CBOT, indicative only. "
        "Open = CBOT and FX since the contract date are on the Open contracts sheet.",
    ]
    for i, tx in enumerate(notes):
        ws0.merge_cells(start_row=3 + i, start_column=1, end_row=3 + i, end_column=16)
        put(ws0, 3 + i, 1, tx, italic=True, color=GREY, wrap=True)
        ws0.row_dimensions[3 + i].height = 30
    put(ws0, 6, 1, f"Neutral band (± {unit})", bold=True)
    put(ws0, 6, 3, band, F2, inp=True)
    put(ws0, 6, 4, "a difference smaller than this either way is Neutral", italic=True, color=GREY)
    hr = 9
    for c0, c1, txt, fill in ((8, 11, "ON THE PRICING DAYS (lots priced)", HEAD_FILL), (12, 16, "ON THE RECEIVING DATE", RECV_FILL),
                              (17, 25, "PRICING WINDOW: RECEIVING DATE → WINDOW END (trading days)", HEAD_FILL)):
        ws0.merge_cells(start_row=hr - 1, start_column=c0, end_row=hr - 1, end_column=c1)
        put(ws0, hr - 1, c0, txt, bold=True, fill=fill, align="center")
    heads(ws0, hr, ["Contract", "Vessel", "Status", "MT priced", "First consumption day (estimate)",
                    "Last consumption day (estimate)", f"Fixed / latest CBOT {unit}", f"Avg CBOT {unit}",
                    f"Difference {unit}", "USD", "Result", "Receiving date", f"CBOT that day {unit}", f"Difference {unit}",
                    "USD", "Result", f"Avg CBOT {unit}", f"Difference {unit}", "USD on lots priced", f"Lowest CBOT {unit}",
                    f"Highest CBOT {unit}", "Days cheaper than our fixing", "Avg market FX", "Market FX − contract FX",
                    "FX effect EGP/MT"])
    for c in range(12, 17):
        ws0.cell(hr, c).fill = PatternFill("solid", fgColor=RECV_FILL)
    row = hr + 1
    spans = {}
    for kind, refs, sh, fixcell in (("Fixed", refs_fixed, "Fixed consumption", "A"),
                                    ("Not fixed — indicative", refs_unfixed, "Not fixed consumption", "C")):
        start = row
        for x in refs:
            b, q = x["b"], f"'{sh}'!"
            put(ws0, row, 1, b["contract"], bold=True); put(ws0, row, 2, vessel_of(b["contract_id"]) or b["supplier"])
            put(ws0, row, 3, kind)
            ws0.cell(row, 1).hyperlink = f"#'{sh}'!A{x['t'] - 2}"
            ws0.cell(row, 1).font = Font(bold=True, color="1F5FBF", underline="single")
            f(ws0, row, 4, f"={q}B{x['tr']}", x["mt"], F0)
            put(ws0, row, 5, x["first"], DF); put(ws0, row, 6, x["last"], DF)
            f(ws0, row, 7, f"={q}{fixcell}{x['t']}", x.get("fix") if kind == "Fixed" else b["latest"], F2)
            f(ws0, row, 8, f"={q}C{x['tr']}", x["c_avg"], F2)
            f(ws0, row, 9, f"={q}D{x['tr']}", x["diff"], S2)
            f(ws0, row, 10, f"={q}F{x['tr']}", x["usd"], S0)
            if kind == "Fixed":
                f(ws0, row, 11, f"={q}K{x['tr']}", day_point(x["diff"], band), align="center")
            else:
                put(ws0, row, 11, "Indicative", align="center")
            if x.get("_rrow"):
                rq, rw = "'Receiving date'!", x["_rrow"]
                f(ws0, row, 12, f"={rq}D{rw}", _d(x["rv"]["date"]), DF)
                f(ws0, row, 13, f"={rq}J{rw}", x["r_cbot"], F2)
                f(ws0, row, 14, f"={rq}K{rw}", x["r_diff"], S2)
                f(ws0, row, 15, f"={rq}M{rw}", x["r_usd"], S0)
                f(ws0, row, 16, f"={rq}P{rw}", (vs_market if kind == "Fixed" else fix_now)(x["r_diff"], band), align="center")
            elif b["contract_id"] in rc:
                put(ws0, row, 12, "Not received", italic=True, color=GREY)
            if kind == "Fixed" and x.get("wr"):
                w = x["w"]
                for col, cell, val, fmt in ((17, f"C{x['wr']}", w["avg"], F2), (18, f"D{x['wr']}", w["diff"], S2),
                                            (19, f"F{x['wr']}", w["usd"], S0), (20, f"C{x['lo']}", w["lo"], F2),
                                            (21, f"C{x['hi']}", w["hi"], F2), (22, f"C{x['pc']}", w["pct"], "0%"),
                                            (23, f"L{x['wr']}", w["fx"], F4),
                                            (24, f"M{x['wr']}", w["dfx"], "[>=0.00005]+0.0000;[<=-0.00005]-0.0000;0.0000"),
                                            (25, f"N{x['wr']}", w["fx_egp"], S0)):
                    f(ws0, row, col, f"={q}{cell}", val, fmt)
            row += 1
        if refs:
            spans[kind] = (start, row - 1)
            put(ws0, row, 1, f"Total — {kind.lower()}", bold=True)
            f(ws0, row, 4, f"=SUM(D{start}:D{row - 1})", sum(x["mt"] for x in refs), F0, bold=True)
            f(ws0, row, 10, f"=SUM(J{start}:J{row - 1})", sum(x["usd"] for x in refs), S0, bold=True)
            f(ws0, row, 15, f"=SUM(O{start}:O{row - 1})", sum(x.get("r_usd") or 0 for x in refs), S0, bold=True)
            if kind == "Fixed":
                f(ws0, row, 19, f"=SUM(S{start}:S{row - 1})", sum((x.get("w") or {}).get("usd") or 0 for x in refs), S0, bold=True)
            for c in range(1, 26 if kind == "Fixed" else 17):
                ws0.cell(row, c).fill = PatternFill("solid", fgColor=TOTAL_FILL)
                ws0.cell(row, c).font = Font(bold=True)
            row += 2
    if refs_open:
        heads(ws0, row, ["Open contract", "Vessel", "Pricing", "MT", "Day 0 (receiving date)", "Last day",
                         f"CBOT on day 0 {unit}", f"CBOT now {unit}", f"Δ CBOT since day 0 {unit}",
                         "Δ market FX since day 0", "Our price now excl. tr.", "Local now excl. tr.", "Sav/MT now excl. tr."])
        row += 1
        o0 = row
        for x in refs_open:
            tr_, q, v = x["t"], "'Open contracts'!", x["vals"]
            put(ws0, row, 1, tr_.get("contract"), bold=True)
            put(ws0, row, 2, tr_.get("vessel") or tr_.get("supplier") or "")
            put(ws0, row, 3, (tr_.get("pricing") or "") + ("" if tr_.get("received") or not rc else " · not received"))
            ws0.cell(row, 1).hyperlink = f"#'Open contracts'!A{x['top'] - 2}"
            ws0.cell(row, 1).font = Font(bold=True, color="1F5FBF", underline="single")
            f(ws0, row, 4, f"={q}H{x['top']}", _n(tr_.get("mt")), F0)
            f(ws0, row, 5, f"={q}I{x['top']}", _d(tr_["days"][x["i0"]]["date"]), DF)
            f(ws0, row, 6, f"={q}A{x['d1']}", _d(tr_["days"][-1]["date"]), DF)
            f(ws0, row, 7, f"={q}J{x['top']}", v[x["i0"]]["cbot"], F2)
            f(ws0, row, 8, f'=IF(ISNUMBER({q}C{x["d1"]}),{q}C{x["d1"]},"")', v[-1]["cbot"], F2)
            f(ws0, row, 9, f"={q}E{x['tr']}", _sub(v[-1]["cbot"], v[x["i0"]]["cbot"]), S2)
            f(ws0, row, 10, f"={q}H{x['tr']}", _sub(v[-1]["fx"], v[x["i0"]]["fx"]), "[>=0.0005]+0.000;[<=-0.0005]-0.000;0.000")
            for col, src, k in ((11, "J", "own"), (12, "K", "loc")):
                f(ws0, row, col, f'=IF(ISNUMBER({q}{src}{x["d1"]}),{q}{src}{x["d1"]},"")', v[-1][k], F0)
            f(ws0, row, 13, f'=IF(ISNUMBER({q}L{x["d1"]}),{q}L{x["d1"]},"")', v[-1]["sav"], S0)
            row += 1
        signs_inv(ws0, f"I{o0}:J{row - 1}"); signs(ws0, f"M{o0}:M{row - 1}")
    for kind_, (a, b_) in spans.items():
        signs(ws0, f"I{a}:J{b_ + 1}"); signs(ws0, f"N{a}:O{b_ + 1}")
        if kind_ == "Fixed":
            signs(ws0, f"R{a}:S{b_ + 1}"); signs(ws0, f"X{a}:Y{b_}")
    ws0.freeze_panes = f"B{hr + 1}"

    # ── Fixed till pricing: each fixed contract from receiving to its last priced lot only ──
    from .fixed_till_pricing import write_fixed_till_pricing
    till = write_fixed_till_pricing(wb, cache, band=_n(ws0["C6"].value) or 1.0, base=base)

    for s in wb.worksheets:
        s.page_setup.orientation = "landscape"
        s.page_setup.paperSize = s.PAPERSIZE_A4
        s.sheet_properties.pageSetUpPr.fitToPage = True
        s.page_setup.fitToWidth, s.page_setup.fitToHeight = 1, 0
        s.oddFooter.center.text = "&A · page &P of &N"
        s.sheet_view.showGridLines = False
    ws0.sheet_state = "hidden"            # kept for the links and totals; the Receiving date sheet opens first
    wb.active = wb.index(wr_)
    pos = None
    if position is not None:
        from .contracts_position import SHEET as POS_SHEET, SUMMARY as POS_SUMMARY, write_position_sheet, \
            write_summary_sheet
        prow = position.get("rows") or []
        if only is not None:
            prow = [r for r in prow if r.get("contract_id") in only]
        pos = write_position_sheet(wb, prow, as_of=_d(as_of) or dt.date.today(),
                                   factor=position.get("factor") or 0.3937, fx=position.get("fx"),
                                   cbot=position.get("cbot"), rate=position.get("rate"),
                                   rate_note=position.get("rate_note") or "",
                                   title=position.get("title") or "YC Contracts position")
        cache[POS_SHEET] = pos["cache"]
        cache[POS_SUMMARY] = write_summary_sheet(wb, pos, as_of=_d(as_of) or dt.date.today(),
                                                 title=("Corn" if base == "CORN" else base.title()) + " position")
        if position.get("inventory_rows") is not None:
            from .contracts_position import INV_SHEET, write_inventory_sheet
            irows = position["inventory_rows"]
            if only is not None:
                irows = [r for r in irows if r.get("contract_id") in only or r.get("closed")]
            inv = write_inventory_sheet(wb, irows, as_of=_d(as_of) or dt.date.today(),
                                        factor=position.get("factor") or 0.3937, fx_now=position.get("fx"),
                                        title=position.get("title") or "YC Contracts position", index=0,
                                        closed_days=position.get("closed_days") or 15)
            cache[INV_SHEET] = inv["cache"]
        for s_ in wb.worksheets:
            s_.sheet_view.tabSelected = False
        wb.active = 0
        wb.worksheets[0].sheet_view.tabSelected = True
    mtm_res = None
    if mtm is not None:
        from .mtm_locked_sheet import write_mtm_sheet
        mtm_res = write_mtm_sheet(wb, cache, daily=mtm.get("daily"), locked=mtm.get("locked"), live=mtm.get("live"),
                                  recv_rows=recv_rows, recv_values=recv_values, index=0)
        s_ = wb.worksheets[0]
        s_.page_setup.orientation = "landscape"
        s_.sheet_properties.pageSetUpPr.fitToPage = True
        s_.page_setup.fitToWidth, s_.page_setup.fitToHeight = 1, 0
        s_.oddFooter.center.text = "&A · page &P of &N"
        for s_ in wb.worksheets:
            s_.sheet_view.tabSelected = False
        wb.active = 0
        wb.worksheets[0].sheet_view.tabSelected = True
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)
    store_formula_results(path, cache)
    return {"base": base, "fixed_contracts": len(refs_fixed), "fixed_days": sum(len(x["b"]["days"]) for x in refs_fixed),
            "unfixed_contracts": len(refs_unfixed), "unfixed_days": sum(len(x["b"]["days"]) for x in refs_unfixed),
            "open_contracts": len(refs_open), "received_rows": n_recv, "formulas": sum(len(v) for v in cache.values()),
            "fixed_usd": sum(x["usd"] for x in refs_fixed), "fixed_mt": sum(x["mt"] for x in refs_fixed),
            "position_rows": pos["rows"] if pos else 0, "till_pricing": till["summary"],
            "mtm_sections": (mtm_res or {}).get("sections") or [], "recv_rows": recv_rows,
            "open_contracts_mt": open_mt, "open_contracts_n": len(open_rows)}
