"""Market Brief wording and automatic updates. No network, no Windows needed."""
import datetime as dt
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET

from prometheus_core import automation as auto, market_brief as brief

TODAY = dt.date(2026, 12, 23)


def board(base="CORN", **k):
    out = dict(base=base, bias="DOWN", score=-4.0, max_score=6.0, reliability=90,
               signals=[dict(name=n, direction=d, weight=w, why=why) for n, d, w, why in (
                   ("Price trend", -1, 1.0, ""), ("Supply & demand (WASDE)", -1, 2.0, ""), ("Futures curve", 0, .5, ""),
                   ("Fund positioning (CFTC)", -1, 1.0, "Funds sold heavily last week"))],
               price=440.0, factor=.3937, unit="US cents per bushel", contract="MAR-27", quote_date=dt.date(2026, 12, 22),
               closes=[(TODAY - dt.timedelta(days=i), 450.0 - i * .1, "MAR-27") for i in range(170, 0, -1)],
               unpriced=5000.0, months=[("MAR-27", 5000.0)], up10_usd=86614.0, up10_egp=4_700_000.0, egp_complete=True,
               balance=dict(year="2026/27", date="2026-12-10", previous="2026-11-10",
                            now={"US": {"ratio": 11.5}, "World": {"ratio": 21.0}}, prior={"US": {"ratio": 10.5}, "World": {"ratio": 21.0}}),
               sales=None)
    out.update(k)
    return out


def model(**k):
    out = dict(today=TODAY, generated="2026-12-23 08:00", boards=[board()],
               deadlines=[dict(base="CORN", mt=5000.0, month="MAR-27", date=dt.date(2027, 2, 26), days=65, kind="First notice")],
               events=[dict(date=dt.date(2027, 1, 12), name="WASDE", impact="High")],
               fx=dict(rate=54.0, date="2026-12-22 10:00"), portfolio={}, sources=[dict(title="A", date="1", status="Up to date", warn=False)])
    out.update(k)
    return out


class Wording(unittest.TestCase):
    def test_headline_states_tonnes_cost_direction_and_dates(self):
        text = " ".join(brief.headline(model()))
        for part in ("5,000 MT", "EGP 4.7 million", "lower prices for corn", "26 February 2027 (in 65 days)", "12 January 2027"):
            self.assertIn(part, text)

    def test_incomplete_egp_is_not_shown_as_a_total(self):
        m = model(boards=[board(egp_complete=False)])
        self.assertIn("USD 87,000", " ".join(brief.headline(m)))
        self.assertTrue(brief.cost(m["boards"][0]).startswith("USD"))

    def test_deadline_outranks_the_direction(self):
        near = [dict(base="CORN", mt=5000.0, month="MAR-27", date=TODAY + dt.timedelta(days=5), days=5, kind="Deadline")]
        self.assertIn("Decide now", brief.step(board(), model(deadlines=near)))
        near[0].update(days=-1, date=TODAY - dt.timedelta(days=1))
        self.assertIn("Urgent", brief.step(board(), model(deadlines=near)))
        self.assertIn("Urgent", " ".join(brief.headline(model(deadlines=near))))

    def test_nothing_unpriced_needs_no_action(self):
        self.assertEqual(brief.step(board(unpriced=0), model()), "No action needed.")

    def test_no_signals_is_not_called_balanced(self):
        self.assertEqual(brief.verdict(board(signals=[], bias="BALANCED"))[2], "Not enough data")

    def test_fund_reason_matches_its_cause(self):
        rows, neutral = brief.reasons(board())
        self.assertEqual(rows[0]["name"], "Supply against demand")
        self.assertIn("sold heavily", next(r["text"] for r in rows if "funds" in r["name"]))
        self.assertEqual(len(neutral), 1)

    def test_a_week_across_two_contract_months_is_flagged(self):
        closes = [(d, v, "DEC-26" if d < dt.date(2026, 12, 20) else "MAR-27") for d, v, _l in board()["closes"]]
        self.assertTrue(brief.move(board(closes=closes), 5)["rolled"])
        self.assertFalse(brief.move(board(), 5)["rolled"])

    def test_supply_in_days(self):
        s = brief.supply(board())
        self.assertAlmostEqual(s["areas"][0]["now"], 11.5 * 3.65)
        self.assertIn("more stock", brief.supply_text(s, "CORN"))

    def test_changes_since_the_last_brief(self):
        old = brief.facts(model())
        self.assertEqual(brief.changes(old, model()), [])
        self.assertIsNone(brief.changes(None, model()))
        new = model(boards=[board(bias="UP", price=460.0, unpriced=2000.0)])
        text = " ".join(t for _tone, t in brief.changes(old, new))
        for part in ("from lower prices to higher prices", "rose 4.5%", "3,000 MT less"):
            self.assertIn(part, text)

    def test_price_change_is_not_reported_across_a_roll(self):
        old = brief.facts(model(boards=[board(contract="DEC-26", price=400.0)]))
        self.assertFalse(any("CBOT price" in t for _x, t in brief.changes(old, model())))

    def test_warnings_name_old_prices_and_missing_rate(self):
        text = " ".join(brief.warnings(model(boards=[board(quote_date=dt.date(2026, 12, 1))], fx={})))
        self.assertIn("price is old for corn", text)
        self.assertIn("no USD/EGP rate", text)

    def test_pdf_is_written_even_with_almost_no_data(self):
        try:
            import reportlab  # noqa: F401
            from pypdf import PdfReader
        except ImportError:
            self.skipTest("reportlab and pypdf are needed")
        empty = board(signals=[], price=None, closes=[], balance=None, unpriced=0, up10_usd=0, up10_egp=0, quote_date=None, bias="BALANCED")
        with tempfile.TemporaryDirectory() as d:
            for name, m in (("full", model()), ("empty", model(boards=[empty], deadlines=[], events=[], fx={}, sources=[]))):
                path = os.path.join(d, name + ".pdf")
                brief.write_pdf(brief.compose(m), path)
                pages = [p.extract_text() for p in PdfReader(path).pages]
                self.assertEqual(len(pages), 3)
                self.assertIn("In short", pages[0])


class Timing(unittest.TestCase):
    schedule = {"wasde_dates": {"dates": ["2026-12-10"]}}

    def at(self, minutes):
        return auto.eastern_to_local(dt.date(2026, 12, 10), 12) + dt.timedelta(minutes=minutes)

    def test_us_time_change(self):
        winter, summer = auto.eastern_to_local(dt.date(2026, 12, 10), 12), auto.eastern_to_local(dt.date(2026, 7, 10), 12)
        self.assertEqual(winter.astimezone(dt.timezone.utc).hour, 17)
        self.assertEqual(summer.astimezone(dt.timezone.utc).hour, 16)

    def test_report_is_fetched_after_release_and_retried_until_it_is_there(self):
        checks = {"WASDE": {"at": self.at(-60).isoformat()}}
        due = lambda m, have=None: "WASDE" in auto.after_release(self.schedule, checks, self.at(m), have=have)
        self.assertFalse(due(5))
        self.assertTrue(due(11))
        checks["WASDE"]["at"] = self.at(12).isoformat()
        self.assertFalse(due(20))
        self.assertTrue(due(35, {"WASDE": "2026-11-28"}))
        self.assertFalse(due(35, {"WASDE": "2026-12-28"}))
        self.assertFalse(due(3 * 24 * 60))

    def test_one_brief_a_day_unless_something_changed(self):
        m = model()
        facts = brief.facts(m)
        mark = auto.fingerprint(facts, {"WASDE": "10 Dec"})
        log = []
        self.assertEqual(auto.brief_due(log, TODAY, mark), "new")
        auto.remember(log, {"date": TODAY.isoformat(), "mark": mark, "facts": facts})
        self.assertEqual(auto.brief_due(log, TODAY, mark), "")
        self.assertEqual(auto.brief_due(log, TODAY, auto.fingerprint(facts, {"WASDE": "12 Jan"})), "update")
        self.assertEqual(auto.brief_due(log, TODAY + dt.timedelta(days=1), mark), "new")
        self.assertIsNone(auto.previous_facts(log, TODAY))
        self.assertEqual(auto.previous_facts(log, TODAY + dt.timedelta(days=1)), facts)
        auto.remember(log, {"date": TODAY.isoformat(), "mark": mark, "facts": facts})
        self.assertEqual(len(log), 1)

    def test_mark_survives_saving(self):
        import json
        mark = auto.fingerprint(brief.facts(model()), {"a": "b"})
        self.assertEqual(json.loads(json.dumps(mark)), mark)


class Background(unittest.TestCase):
    def test_only_one_writer(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = auto.Lock(os.path.join(d, "x.lock")), auto.Lock(os.path.join(d, "x.lock"))
            self.assertTrue(a.acquire("background"))
            self.assertFalse(b.acquire("app"))
            self.assertEqual(b.owner(), "background")
            b.ask_to_stop()
            self.assertTrue(a.asked_to_stop())
            a.release()
            self.assertTrue(b.acquire("app"))
            b.clear_stop()
            self.assertFalse(b.asked_to_stop())
            b.release()

    def test_times(self):
        self.assertEqual(auto.clocks("20:00, 8:5"), ["08:05", "20:00"])
        for bad in ("", "25:00", "morning"):
            with self.assertRaises(ValueError):
                auto.clocks(bad)

    def test_task_is_valid_xml_with_escaped_paths(self):
        seen = {}

        def runner(args):
            with open(args[args.index("/XML") + 1], encoding="utf-16") as f:
                seen["xml"] = f.read()
            seen["args"] = args
            return True, "ok"
        self.assertTrue(auto.install(r"C:\A & B\pythonw.exe", '"C:\\A & B\\app.py" --background', r"C:\A & B", "08:00, 20:00", runner, TODAY)[0])
        root = ET.fromstring(seen["xml"].split("?>", 1)[1])
        ns = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
        self.assertEqual([e.text for e in root.iter(ns + "StartBoundary")], ["2026-12-23T08:00:00", "2026-12-23T20:00:00"])
        self.assertEqual(next(root.iter(ns + "Command")).text, r"C:\A & B\pythonw.exe")
        self.assertIn("/Create", seen["args"])
        self.assertFalse(os.path.exists(seen["args"][seen["args"].index("/XML") + 1]))

    def test_command_for_exe_and_script(self):
        self.assertEqual(auto.command("C:/P.exe", "x", True), ("C:/P.exe", "--background"))
        self.assertEqual(auto.command("/usr/bin/python3", "/a b/p.py"), ("/usr/bin/python3", '"/a b/p.py" --background'))


if __name__ == "__main__":
    unittest.main()
