"""How much of a contract has arrived so far.

A contract can be received over many days. ``received_log`` on the contract holds what the user entered:
[{"date": ISO day, "mt": total received up to the end of that day}]. Without it the whole quantity counts as
received on the storage start, as it always has. With it, the first total lands on the storage start, every
later increase lands on its own day, and the rest of the contract is still on the way: never stock.
"""

from __future__ import annotations

import datetime as dt

from .numbers import to_float


def _day(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _log(contract):
    rows = {}
    for r in (contract or {}).get("received_log") or []:
        d, mt = (_day(r.get("date")), to_float(r.get("mt"), None)) if isinstance(r, dict) else (None, None)
        if d is not None and mt is not None and mt >= 0:
            rows[d] = mt
    return sorted(rows.items())


def received_so_far(contract, as_of=None):
    """(MT, ISO day it was entered for) by ``as_of``, or (None, "") when nothing was entered."""
    log, limit = _log(contract), _day(as_of)
    if not log:
        return None, ""
    seen = [(d, mt) for d, mt in log if limit is None or d <= limit]
    if not seen:
        return 0.0, ""
    d, mt = seen[-1]
    qty = to_float(contract.get("qty_mt"), None)
    return (min(mt, qty) if qty else mt), d.isoformat()


def still_to_come(contract, as_of=None):
    """Tonnes of a part-received contract still on the way; None when no received figure was entered."""
    got, _ = received_so_far(contract, as_of)
    qty = to_float((contract or {}).get("qty_mt"), None)
    return None if got is None or not qty else max(qty - got, 0.0)


def rest_due(contract, as_of):
    """The receiving end, ISO, when the contract is part-received and that day is still ahead; else ''."""
    end = _day((contract or {}).get("receiving_end"))
    return end.isoformat() if (still_to_come(contract, as_of) or 0) > 1e-6 and end and end > _day(as_of) else ""


def set_received(contract, mt, day):
    """Enter ``mt`` as the total received up to ``day`` (None clears the log). Later entries are replaced and
    earlier ones never exceed the new total. Returns True when the contract changed."""
    before = [dict(r) for r in contract.get("received_log") or [] if isinstance(r, dict)]
    if mt is None:
        contract.pop("received_log", None)
        return bool(before)
    day = _day(day)
    log = [(d, min(x, mt)) for d, x in _log(contract) if d < day] + [(day, float(mt))]
    contract["received_log"] = [{"date": d.isoformat(), "mt": x} for d, x in log]
    return contract["received_log"] != before


def arrivals(contract, start, as_of):
    """The contract's arrivals [{"date", "mt"}] for the stock walk, or None when no figure was entered.

    The first total lands on ``start`` (the storage start). A remainder with a receiving end still ahead is
    expected on that day; without one it is on the way with no date and is left out."""
    log = _log(contract)
    if not log:
        return None
    start, as_of = _day(start), _day(as_of)
    qty = to_float(contract.get("qty_mt"), None)
    out, done = [], 0.0
    for d, total in log:
        total = min(total, qty) if qty else total
        if total - done > 1e-9:
            out.append({"date": (min(start, d) if not out and start else d).isoformat(), "mt": total - done})
            done = total
    due = rest_due(contract, as_of)
    if due and qty and qty - done > 1e-9:
        out.append({"date": due, "mt": qty - done})
    return out


def check_entry(mt_text, day_text, qty, start, today):
    """Read the two form boxes. Returns (mt or None, day, problem text or '')."""
    mt_text = str(mt_text or "").strip().replace(",", "")
    if not mt_text:
        return None, None, ""
    mt = to_float(mt_text, None)
    day = _day(day_text) if str(day_text or "").strip() else today
    if mt is None or mt < 0:
        return None, None, "Received So Far must be a number of tonnes, for example 2000."
    if day is None:
        return None, None, "The 'as of' date must be written YYYY-MM-DD."
    if day > today:
        return None, None, "The 'as of' date is in the future. Enter only what has already arrived."
    if not qty:
        return None, None, "Enter the contract's Qty MT first."
    if mt > qty + 1e-6:
        return None, None, (f"Received So Far ({mt:,.0f} MT) is more than the contract ({qty:,.0f} MT). "
                            "If the extra tonnes really arrived, raise Qty MT first.")
    if mt > 0 and _day(start) is None:
        return None, None, "Enter the Storage Start too: the first day this contract was received."
    return mt, day, ""
