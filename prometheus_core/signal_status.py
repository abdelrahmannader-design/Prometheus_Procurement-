"""Dates and refresh outcomes for the nine Market Signals inputs.

The score is computed by market_signals as before. These checks describe the
specific inputs that actually voted, including old cached readings.
"""
from __future__ import annotations

import datetime as dt
import re

from .cbot_contract import front_contract
from .contracts_position import cbot_holidays

NASS_PARTS = ("weeks", "progress", "yield", "production", "stocks", "states")
CROP_NAMES = {"CORN":"Corn", "WHEAT":"Wheat", "SBM":"Soybeans", "SOYBEAN":"Soybeans"}
# First string also matches the scorer's signal name. Keep row order stable even
# if a report goes out of season.
SIGNALS = {
    "cot": ("Fund positioning (CFTC)", "Fund positioning", "CFTC · weekly"),
    "curve": ("Futures curve", "Futures curve", "CBOT · delayed"),
    "trend": ("Price trend", "Price trend", "CBOT history"),
    "season": ("Seasonality (own history)", "Seasonality", "CBOT history"),
    "wasde": ("Supply & demand (WASDE)", "Supply & demand", "WASDE · monthly"),
    "weeks": ("US crop condition (USDA)", "Crop condition", "NASS · weekly"),
    "progress": ("Crop progress (USDA)", "Crop progress", "NASS · weekly"),
    "yield": ("Yield forecast (USDA)", "Yield forecast", "NASS · seasonal"),
    "stocks": ("Grain stocks (USDA)", "Grain stocks", "NASS · quarterly"),
}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def day(value):
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def time_label(value):
    date = day(value)
    if not date:
        return "—"
    clock = str(value)[11:16]
    return date.strftime("%d %b %Y") + ("  " + clock if re.fullmatch(r"\d\d:\d\d", clock) else "")


def month_start(text):
    text = str(text or "").strip().lower()
    for fmt in ("%Y-%m", "%m/%Y", "%Y/%m"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"([a-z]{3,9})[\s./-]+(\d{4}|\d{2})", text)
    if m and m[1][:3] in MONTHS and int(m[2]):
        return dt.date(int(m[2]) + (2000 if len(m[2]) == 2 else 0), MONTHS.index(m[1][:3])+1, 1)
    return day(text)


def error_reason(error):
    """Never show raw HTTP messages: a request URL can contain the NASS key."""
    text = str(error or "").lower()
    if str(error) in {"Check API key", "No new data", "Rate limited", "TLS error", "Edit kept",
                      "Manual kept","Newer saved","Invalid WASDE date","Old WASDE release",
                      "Incomplete WASDE","History gap","No quote date"}:
        return str(error)
    if not text:
        return ""
    if "no data" in text or "no usable" in text or "no managed-money" in text or "no quote" in text:
        return "No new data"
    if "getaddrinfo" in text or "name resolution" in text or "dns" in text:
        return "DNS failed"
    if "refused the api key" in text or "invalid key" in text or "invalid api" in text:
        return "Check API key"
    if "timeout" in text or "timed out" in text:
        return "Timed out"
    if "certificate" in text or "ssl" in text:
        return "TLS error"
    if "429" in text:
        return "Rate limited"
    return "Fetch failed"


def merge_nass(previous, incoming):
    """Partial success never dates an old section with a newer retrieval time."""
    saved = dict(previous or {})
    stamps = dict(saved.get("part_fetched") or {})
    for key in NASS_PARTS:
        if key not in stamps and saved.get(key):
            stamps[key] = saved.get("fetched", "")
        if not incoming.get(key):
            continue
        saved[key] = incoming[key]
        stamps[key] = incoming["fetched"]
        if key == "weeks":
            saved["last_year"] = incoming.get("last_year") or []
    if any(incoming.get(k) for k in NASS_PARTS):
        saved.update(fetched=incoming["fetched"], part_fetched=stamps)
    return saved


def period_label(nass, key):
    """Legacy series were requested for the retrieval year only."""
    part = nass.get(key) or {}
    period = str(part.get("period") or "").strip()
    stamp = day((nass.get("part_fetched") or {}).get(key, nass.get("fetched")))
    year = part.get("year") or (stamp.year if stamp else "")
    return f"{period} {year}".strip() if period else ""


def apply_fetch(ms, result, completed):
    """Only refresh the feeds in this batch. WASDE has its own update path."""
    for kind in ("cot", "curve"):
        ms[kind].update(result.get(kind) or {})
    for base, parts in (result.get("nass") or {}).items():
        saved = merge_nass(ms["nass"].get(base), parts)
        if saved:
            ms["nass"][base] = saved
    refreshed = result.get("groups", ("Curve", "CFTC", "USDA"))
    errors = {k:v for k,v in ms["errors"].items() if k.split(" ",1)[0] not in refreshed}
    errors.update({k: error_reason(v) for k, v in result["errors"].items()})
    ms["errors"] = errors
    ms["last_fetch"] = completed  # legacy clients read this as the batch timestamp
    ms["last_attempt"] = completed
    ms["fetch_summary"] = result.get("summary", "")


def previous_session(today):
    d = today - dt.timedelta(days=1)
    while d.weekday() >= 5 or d in cbot_holidays(d.year):
        d -= dt.timedelta(days=1)
    return d


def _age(d, today):
    if d is None:
        return ""
    n = (today-d).days
    return "Future date" if n < 0 else "Today" if not n else "Yesterday" if n == 1 else f"{n} days ago"


def _period_status(d, today):
    if not d or d > today:
        return "Check date"
    age = (today.year-d.year)*12 + today.month-d.month
    return "Recent" if age == 0 else "Previous month" if age == 1 else "Stale"


def describe(state, base, today, result, series):
    from .market_feeds import cache
    public=cache(state)
    stock_dates=[day(r["date"]) for rows in public.get("calendar",{}).get("months",{}).values()
                 for r in rows if r["name"]=="Grain Stocks" and day(r["date"]) and day(r["date"])<today]
    ms = state.get("market_signals", {}) or {}
    nass = (ms.get("nass") or {}).get(base) or {}
    cot = (ms.get("cot") or {}).get(base) or {}
    cv = (ms.get("curve") or {}).get(base) or {}
    wasde = (ms.get("wasde") or {}).get(base) or {}
    errors = ms.get("errors") or {}
    has_key = bool(((state.get("ui") or {}).get("nass_api_key") or "").strip())
    usda = "USDA " + CROP_NAMES.get(base, base.title())
    session = previous_session(today)
    used = {s["name"]: s for s in result["signals"]}
    latest = next((d for d, v in reversed(series) if v), "")
    hist = next((r for r in reversed(state.get("cbot_history") or [])
                 if latest and r.get("date")==latest and str(r.get("commodity","")).upper()==base), {})
    rows = {}
    for key, (name, title, source) in SIGNALS.items():
        sig = used.get(name)
        voted = sig is not None
        report = (sig or {}).get("as_of", "")
        stamp = detail = failure = clock = ""
        status = None
        d = None
        age = ""
        if key == "cot":
            stamp = cot.get("fetched")
            failure = errors.get("CFTC " + base)
            d = day(report)
            if d:
                status = "Stale" if (today-d).days > 10 else "Recent"
            detail = "Positions are dated Tuesday and usually released Friday. Check after 10 days."
        elif key == "curve":
            stamp = cv.get("fetched")
            failure = errors.get("Curve " + base)
            dates = [day(cv.get(field)) for field in ("front_time", "deferred_time")]
            d = min(dates) if all(dates) else None
            report = ""  # the old as_of was a download date, not a quote
            front = front_contract(base, today) or {}
            mismatch = cv.get("front_symbol") and cv["front_symbol"] != front.get("symbol")
            if d:
                quote = min(str(cv[k]) for k in ("front_time", "deferred_time"))
                clock = time_label(quote).split("  ")[1] if "  " in time_label(quote) else ""
                status = "Stale" if d < session else "Recent"
                if max(dates) > today:
                    status = "Check date"
            elif day(stamp) and day(stamp) < session:
                status = "Stale"
            if mismatch:
                status = "Stale"
            if voted:
                report = "" if d else "Quote date unknown"
            detail = ("Front contract changed. Refresh both prices." if mismatch else
                      "Shows the older quote. Both must be from the last trading day or later."
                      if d else "Refresh both contracts to obtain quote dates.")
            if cv.get("front_symbol"):
                detail = f"{cv['front_symbol']} / {cv.get('symbol','')}  ·  " + detail
        elif key in ("trend", "season"):
            d = day(latest)
            stamp = hist.get("fetched_at") or hist.get("fetched")
            history = (ms.get("history_updates") or {}).get(base) or {}
            if history.get("date") == latest:
                stamp = history.get("saved") or stamp
            failure = errors.get("History " + base)
            if key == "season":
                failure = errors.get("History " + base + " season") or failure
            if d:
                if key == "season":
                    status = "Historical" if (today-d).days <= 45 else "Stale"
                elif d < session:
                    status = "Stale"
                elif hist.get("final") is False:
                    status = "Provisional"
                else:
                    status = "Recent"
            if not voted and d:
                status = "Limited"
            if key == "season":
                detail = "Next month's pattern needs two years of observations. Check history after 45 days."
            elif hist.get("final") is False:
                detail = "The newest price is provisional. Refresh history after the close is confirmed."
            else:
                detail = "Needs 60 closes and a price from at least the previous trading day."
        elif key == "wasde":
            failure = errors.get("WASDE " + base, errors.get("WASDE"))
            stamp = wasde.get("imported_at") or wasde.get("saved_at")
            report = str(wasde.get("month") or "").strip()
            d = day(wasde.get("report_date"))
            month = d or month_start(report)
            status = _period_status(month, today)
            if not d and month:
                report = month.strftime("%b %Y")
            if report and not month:
                report = report + " (year unknown)" if report[:3].lower() in MONTHS else report
            source = "WASDE · " + ("USDA auto" if wasde.get("automatic") else
                                    "imported" if wasde.get("imported_at") else "manual")
            if not wasde:
                source = "WASDE · monthly"
            detail = "Automatically compares two USDA releases for the same marketing year. Settings has manual options."
            dates=[day(x) for x in public.get("wasde_dates",{}).get("dates",[]) if day(x) and day(x)<today]
            if d and dates and d<max(dates) and status=="Recent":
                status="Check date"
                detail=f"USDA scheduled a later report for {max(dates):%d %b %Y}. Check the release."
            elif d and dates and d==max(dates) and status=="Previous month":
                status="Recent"
        else:
            part = nass.get(key)
            stamps = nass.get("part_fetched")
            stamp = ((stamps.get(key) if stamps is not None else nass.get("fetched")) if part else "")
            failure = errors.get(usda + " " + key) or errors.get(usda)
            if key in ("weeks","progress"):
                d = day(report) if voted else max((day(r.get("week_ending")) for r in part or []
                                                    if day(r.get("week_ending"))), default=None)
                if d:
                    status = "Recent" if (today-d).days <= 10 else "Stale"
                    if not voted:
                        status = "Inactive"
                detail = ("Ratings older than 30 days are excluded. Reports may pause outside the growing season."
                          if key == "weeks" else "Requires an active stage reported in the last 21 days and an average.")
            elif key == "yield":
                report = period_label(nass,key)
                tokens = report.split()
                month = month_start(f"{tokens[0]} {tokens[-1]}") if tokens else None
                if len(tokens) == 2 and tokens[0].lower() == "final" and tokens[-1].isdigit():
                    year = int(tokens[-1])
                    status = ("Check date" if year > today.year else "Historical" if year == today.year
                              or (year == today.year - 1 and today.month <= 2) else "Stale")
                else:
                    status = _period_status(month,today)
                if part and not voted:
                    status = "Limited"
                detail = "Needs two estimates from one crop year. Final figures describe a completed season."
            else:
                last = part[-1] if part else {}
                try:
                    d = dt.date(int(last["year"]), 3*int(last["quarter"]), 1)
                except (TypeError, ValueError, KeyError):
                    d = None
                if d:
                    status = "Stale" if (today-d).days > 135 else "Recent"
                    if not voted:
                        status = "Limited"
                detail = "Quarterly comparison with last year. Check after 135 days to allow for publication lag."
                if voted and d and stock_dates and (max(stock_dates)-d).days>60:
                    status="Stale"
                    detail=f"USDA scheduled a newer stocks report for {max(stock_dates):%d %b %Y}. Check the release."
            if not has_key:
                detail = "Add a NASS key in Settings to refresh. " + detail
                if not part:
                    status = "Key needed"
        if not voted and status not in ("Inactive", "Limited", "Key needed"):
            status = "No data"
        if d:
            report = d.strftime("%d %b %Y")
            age = _age(d,today)
            if clock:
                age = f"{clock}  ·  {age}"
            if d > today:
                status = "Check date"
        if day(stamp) and day(stamp) > today:
            status = "Check date"
        status = status or ("Check date" if voted else "No data")
        error = error_reason(failure)
        if key in NASS_PARTS and not has_key:
            error = "No API key"
        if error and status == "Recent":
            status = "Cached"
        review = bool(error or status not in ("Recent", "Historical", "Inactive"))
        tone = ("rose" if error and error!="No new data" or status=="Stale" else "mint" if status=="Recent"
                else "sky" if status in ("Historical","Inactive") else "amber")
        rows[key] = dict(key=key, name=name, title=title, source=source, report=report or "—",
                         age=age, saved=time_label(stamp), status=status, error=error, detail=detail,
                         voted=voted, review=review, tone=tone)
    return rows


def summary(rows):
    counted = [r for r in rows.values() if r["voted"]]
    review = sum(r["review"] for r in counted)
    failed = sum(bool(r["error"]) for r in rows.values())
    return dict(used=len(counted), review=review, failed=failed,
                missing=len(rows)-len(counted))
