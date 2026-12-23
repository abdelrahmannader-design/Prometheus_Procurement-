"""The last day a contract's CBOT may be fixed.

First notice day is only the exchange's limit. The supplier's contract usually ends pricing earlier:
  * ADM: 30 days from the delivery date, and close or roll 48 hours before first notice day;
  * COFCO: 60 days after the last bill of lading date.
A date typed on the contract always wins. Otherwise the earliest of the supplier's term and first notice day.
"""

from __future__ import annotations

import datetime as dt

TERMS = (
    {"names": ("ADM", "MEDSOFTS"), "days": 30, "from": "delivery", "notice_days": 2},
    {"names": ("COFCO",), "days": 60, "from": "bl", "notice_days": 0},
)


def _day(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _short(d):
    return f"{d.day} {d:%b %Y}"


def terms_of(supplier):
    words = str(supplier or "").upper().replace("-", " ").replace("/", " ").split()
    return next((t for t in TERMS if any(n in words for n in t["names"])), None)


def price_by(contract, first_notice=None, override=None):
    """{"date", "kind", "basis", "missing"} for one contract.

    ``kind``: "Deadline" when the date comes from the contract (typed, or the supplier's term), "First notice"
    when only the exchange's date applies, "Unknown" without either. ``missing`` names the date to enter when
    the supplier's term could not be worked out exactly, else ''. ``override``: a date saved elsewhere."""
    c = contract or {}
    typed = _day(override) or _day(c.get("pricing_deadline")) or _day(c.get("fixation_deadline"))
    if typed:
        return {"date": typed, "kind": "Deadline", "basis": "date you entered", "missing": ""}
    fnd, terms = _day(first_notice), terms_of(c.get("supplier"))
    options, missing = [], ""
    if fnd:
        options.append((fnd, "First notice", "first notice day"))
    if terms:
        days, start = terms["days"], _day(c.get("storage_start")) or _day(c.get("delivery_date"))
        if fnd and terms["notice_days"]:
            options.append((fnd - dt.timedelta(days=terms["notice_days"]), "Deadline", "48 hours before first notice day"))
        if terms["from"] == "bl":
            bl = _day(c.get("bl_date"))
            if bl:
                options.append((bl + dt.timedelta(days=days), "Deadline", f"{days} days after the B/L date, {_short(bl)}"))
            else:
                missing = "B/L date"
                if start:      # loading is always before arrival, so the real date is earlier than this one
                    options.append((start + dt.timedelta(days=days), "Deadline",
                                    "latest possible date"))
        elif start:
            options.append((start + dt.timedelta(days=days), "Deadline", f"{days} days after delivery started, {_short(start)}"))
        else:
            missing = "delivery date"
    if not options:
        return {"date": None, "kind": "Unknown", "basis": "", "missing": missing or "futures month"}
    date, kind, basis = min(options, key=lambda o: o[0])
    if missing:                            # the real date can only be earlier
        basis = f"latest possible: enter the {missing}"
    return {"date": date, "kind": kind, "basis": basis, "missing": missing}


def check_entry(bl_text, by_text, today):
    """Read the two form boxes. Returns (B/L date ISO or '', price-by date ISO or '', problem text or '')."""
    out = []
    for name, text in (("B/L Date", bl_text), ("Price By", by_text)):
        text = str(text or "").strip()
        d = _day(text) if text else None
        if text and (d is None or len(text) != 10):
            return "", "", f"{name} must be a date written YYYY-MM-DD, or left blank."
        out.append(d.isoformat() if d else "")
    if out[0] and _day(out[0]) > today:
        return "", "", "The B/L Date is in the future. Enter the date printed on the bill of lading."
    return out[0], out[1], ""
