"""The last pricing date of a contract: the supplier's term, a typed date, or first notice day."""
import datetime as dt

from prometheus_core.price_by import check_entry, price_by, terms_of
from prometheus_core.pricing_radar import contract_deadline, deadline_key, radar

FND = dt.date(2027, 2, 26)
TODAY = dt.date(2026, 12, 23)


def test_terms_match_whole_words_only():
    assert terms_of("ADM Medsofts")["days"] == 30 and terms_of("adm-medsofts")["days"] == 30
    assert terms_of("COFCO International")["days"] == 60
    assert terms_of("Admiral Trading") is None and terms_of("") is None and terms_of(None) is None


def test_adm_counts_thirty_days_from_the_first_delivery():
    by = price_by({"supplier": "ADM", "storage_start": "2026-12-05"}, FND)
    assert by["date"] == dt.date(2027, 1, 4) and by["kind"] == "Deadline" and by["missing"] == ""
    late = price_by({"supplier": "ADM", "storage_start": "2027-02-10"}, FND)
    assert late["date"] == dt.date(2027, 2, 24) and "48 hours" in late["basis"]
    none = price_by({"supplier": "ADM"}, FND)
    assert none["date"] == dt.date(2027, 2, 24) and none["basis"] == "latest possible: enter the delivery date"


def test_cofco_counts_sixty_days_from_the_bill_of_lading():
    c = {"supplier": "COFCO", "storage_start": "2026-12-17"}
    by = price_by(dict(c, bl_date="2026-11-23"), FND)
    assert by["date"] == dt.date(2027, 1, 22) and by["missing"] == "" and "23 Nov 2026" in by["basis"]
    # without the B/L date: no later than 60 days after arrival, and it says what to enter
    guess = price_by(c, FND)
    assert guess["date"] == dt.date(2027, 2, 15) and guess["basis"] == "latest possible: enter the B/L date"


def test_first_notice_day_caps_the_term_and_a_typed_date_wins():
    far = {"supplier": "COFCO", "bl_date": "2027-01-20"}
    assert price_by(far, FND)["kind"] == "First notice" and price_by(far, FND)["date"] == FND
    typed = dict(far, pricing_deadline="2027-01-15")
    assert price_by(typed, FND)["date"] == dt.date(2027, 1, 15)
    assert price_by(typed, FND, "2027-01-10")["date"] == dt.date(2027, 1, 10)      # saved on Market desk
    other = price_by({"supplier": "Someone"}, FND)
    assert (other["date"], other["kind"]) == (FND, "First notice")
    assert price_by({"supplier": "Someone"})["kind"] == "Unknown"


def test_check_entry():
    assert check_entry("", "", TODAY) == ("", "", "")
    assert check_entry("2026-11-23", "2027-01-22", TODAY) == ("2026-11-23", "2027-01-22", "")
    assert "YYYY-MM-DD" in check_entry("23/11", "", TODAY)[2]
    assert "future" in check_entry("2026-12-30", "", TODAY)[2]


def _c(name, supplier, start, **k):
    return dict({"name": name, "supplier": supplier, "commodity": "CORN-BRZ", "status": "Open", "qty_mt": 4000.0,
                 "storage_start": start, "delivery_date": start, "futures_month": "MAR-27"}, **k)


def test_radar_uses_the_contracts_own_dates():
    book = {"A": _c("adm", "ADM", "2026-12-05"), "C": _c("cofco", "COFCO", "2026-12-17", bl_date="2026-11-23"),
            "X": _c("other", "Someone", "2026-12-10")}
    out = radar(book, TODAY)
    assert [(r["contract"], r["deadline"].isoformat(), r["days_left"]) for r in out["rows"]] == [
        ("adm", "2027-01-04", 7), ("cofco", "2027-01-22", 20), ("other", "2027-02-26", 43)]
    assert [g["contracts"] for g in out["months"]] == [1, 1, 1]
    assert len(out["alerts"]) == 1 and "last pricing date (Mon 04 Jan)" in out["alerts"][0][1]
    assert "roll" not in out["alerts"][0][2]            # the supplier's term does not move with the futures month


def test_the_last_pricing_date_itself_can_still_be_used():
    c = _c("adm", "ADM", "2026-12-05")
    on, after = contract_deadline("A", c, dt.date(2027, 1, 4)), contract_deadline("A", c, dt.date(2027, 1, 5))
    assert (on["days_left"], on["passed"]) == (1, False) and (after["days_left"], after["passed"]) == (0, True)


def test_a_date_saved_on_market_desk_is_used_everywhere():
    saved = {deadline_key("A", "CORN", "MAR-27"): "2027-01-08"}
    book = {"A": _c("adm", "ADM", "2026-12-05")}
    assert contract_deadline("A", book["A"], TODAY, saved)["date"] == dt.date(2027, 1, 8)
    assert radar(book, TODAY, deadlines=saved)["rows"][0]["deadline"] == dt.date(2027, 1, 8)
