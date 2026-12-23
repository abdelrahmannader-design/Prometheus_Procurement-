"""Part-received contracts: only what has arrived is stock (invented numbers)."""
import datetime as dt

import openpyxl
import pytest

from prometheus_core import receipts as R
from prometheus_core.cbot_overview import fifo_consumption_dates
from prometheus_core.contracts_position import SHEET, date_the_rest, delivery_text, position_rows, write_position_sheet
from prometheus_core.inventory import build_daily_fifo_inventory

DAY = dt.date(2026, 5, 20)


def _contract(**kw):
    return {"qty_mt": 1000.0, "storage_start": "2026-05-10", **kw}


def _lot(c, cid="A", as_of=DAY):
    parts = R.arrivals(c, c["storage_start"], as_of)
    lot = {"lot_id": f"CONTRACT-{cid}", "contract_id": cid, "commodity": "CORN", "delivery_date": c["storage_start"],
           "original_mt": c["qty_mt"]}
    return lot if parts is None else dict(lot, original_mt=R.received_so_far(c, as_of)[0], arrivals=parts,
                                          contract_mt=c["qty_mt"])


def _stock(lots, as_of=DAY, counts=(), rate=0.0, **kw):
    ev = [{"date": d, "commodity": "CORN", "is_adjustment": True, "adjusted_qty": q} for d, q in counts]
    return build_daily_fifo_inventory(lots, ev, {"CORN": rate}, as_of=as_of, **kw)["CORN"]


def test_blank_means_the_whole_contract_as_before():
    c = _contract()
    assert R.arrivals(c, c["storage_start"], DAY) is None and R.still_to_come(c) is None
    assert _stock([_lot(c)])["remaining_mt"] == 1000


def test_only_the_received_part_is_stock_and_the_rest_waits_for_its_date():
    c = _contract()
    assert R.set_received(c, 400, "2026-05-18")
    row = _stock([_lot(c)])
    assert row["remaining_mt"] == 400 and row["inbound"] == []
    assert R.still_to_come(c) == 600
    c["receiving_end"] = "2026-05-25"
    row = _stock([_lot(c)])
    assert row["remaining_mt"] == 400
    assert [(x["delivery_date"], x["original_mt"]) for x in row["inbound"]] == [("2026-05-25", 600)]
    # once that day has passed without an update the rest is not assumed to be in
    late = dt.date(2026, 5, 26)
    assert _stock([_lot(c, as_of=late)], late)["remaining_mt"] == 400


def test_an_increase_after_a_stock_count_adds_only_the_new_tonnes():
    c = _contract()
    R.set_received(c, 400, "2026-05-15")
    assert _stock([_lot(c)], counts=[("2026-05-16", 350)])["remaining_mt"] == 350
    R.set_received(c, 700, "2026-05-18")
    row = _stock([_lot(c)], counts=[("2026-05-16", 350)])
    assert row["remaining_mt"] == 650
    (layer,) = row["layers"]                       # one line per contract, not one per arrival
    assert (layer["original_mt"], layer["consumed_mt"], layer["delivery_date"]) == (700, 50, "2026-05-10")


def test_daily_rate_walk_and_the_finish_date_know_the_contract_is_not_complete():
    c = _contract()
    R.set_received(c, 400, "2026-05-15")
    lots = [_lot(c)]
    row = _stock(lots, dt.date(2026, 6, 20), rate=100, record_draws=True, start_on_delivery=True)
    assert sum(d["mt"] for d in row["draws"] if d["lot_id"]) == 400
    assert fifo_consumption_dates(row["draws"], lots, DAY)["A"]["finished"] is False


def test_corrections_replace_later_entries_and_blank_clears():
    c = _contract()
    R.set_received(c, 400, "2026-05-12"); R.set_received(c, 900, "2026-05-15")
    R.set_received(c, 300, "2026-05-15")
    assert c["received_log"] == [{"date": "2026-05-12", "mt": 300}, {"date": "2026-05-15", "mt": 300.0}]
    assert _stock([_lot(c)])["remaining_mt"] == 300
    assert R.set_received(c, 300, "2026-05-15") is False
    assert R.set_received(c, None, None) and "received_log" not in c


def test_nothing_received_yet():
    c = _contract()
    R.set_received(c, 0, "2026-05-15")
    row = _stock([_lot(c)], rate=1)
    assert row["remaining_mt"] == 0 and R.still_to_come(c) == 1000


@pytest.mark.parametrize("args,word", [(("abc", "", 1000, "2026-05-10"), "number"), (("1200", "", 1000, "2026-05-10"), "more than"),
                                       (("5", "2026-05-21", 1000, "2026-05-10"), "future"), (("5", "", 1000, ""), "Storage Start"),
                                       (("5", "20-5", 1000, "2026-05-10"), "YYYY"), (("5", "", None, "2026-05-10"), "Qty")])
def test_bad_entries_are_refused(args, word):
    assert word in R.check_entry(*args, DAY)[2]
    assert R.check_entry("1,000", "", 1000, "2026-05-10", DAY) == (1000, DAY, "")
    assert R.check_entry("", "", 1000, "", DAY) == (None, None, "")


def test_position_sheet_lists_the_rest_as_arriving():
    row = {"contract_id": "A", "contract": "TEST-1", "supplier": "S", "base": "CORN", "commodity": "CORN-BRZ", "qty_mt": 1000.0,
           "delivered_mt": 400.0, "consumed_mt": 0.0, "premium": 150.0, "futures": "JUL-26", "storage_start": "2026-05-10"}
    rows = position_rows([row])
    assert "400 of 1,000 MT in" in delivery_text(rows[0])
    for due, eta in (("", None), ("2026-05-25", dt.date(2026, 5, 25))):
        date_the_rest(rows, {"A": due}, DAY)
        wb = openpyxl.Workbook()
        out = write_position_sheet(wb, rows, as_of=DAY, fx=50, cbot=440, rate=100)
        assert out["stock_mt"] == 400
        cells = [[c.value for c in r] for r in wb[SHEET].iter_rows()]
        line = next(r for r in cells if r[2] and "rest of" in str(r[2]))
        assert line[4] == eta
