"""When to price each contract: pace, limits, break-even and the test on past prices."""
import datetime as dt
import math
import random
import unittest

from prometheus_core import market_brief as brief, pricing_moment as pm

TODAY = dt.date(2027, 1, 13)            # a Wednesday
VIEW = {"place": 0.5, "trend": 0, "sigma": 0.012}


def item(**k):
    out = dict(id="C1", ref="C1", base="CORN", month="MAR-27", mt=5000.0, price=450.0, matched=True, quote_date=TODAY, factor=0.3937, fx=54.0,
               date=dt.date(2027, 2, 26), kind="Deadline", spread=8.0, next_month="MAY-27", breakeven=520.0, saving=1200.0, priced_week=0.0, events=[])
    out.update(k)
    return out


def board(bias="BALANCED", score=0.0, **k):
    out = dict(bias=bias, score=score, max_score=6.0, signals=[1, 2, 3, 4], reliability=90, view=VIEW, track={})
    out.update(k)
    return out


class Pace(unittest.TestCase):
    def test_even_pace_finishes_before_the_date(self):
        mt, days = 1.0, 43
        while mt > 1e-9 and days > 0:
            mt -= mt * pm.pace(days)[0]
            days -= 5
        self.assertLessEqual(mt, 1e-9)
        self.assertGreaterEqual(days, 0)

    def test_lower_prices_expected_still_finishes_in_time(self):
        mt, days = 1.0, 43
        while days > pm.SPARE_DAYS:
            mt -= mt * pm.pace(days, -2)[0]
            days -= 5
        self.assertLessEqual(mt, 1e-9)

    def test_direction_changes_the_speed(self):
        self.assertGreater(pm.pace(40, 2)[0], pm.pace(40)[0])
        self.assertLess(pm.pace(40, -2)[0], pm.pace(40)[0])
        self.assertEqual(pm.pace(4, -2)[0], 1.0)

    def test_thin_margin_and_low_price_speed_up(self):
        self.assertGreater(pm.pace(40, margin=.2)[0], pm.pace(40, margin=3)[0])
        self.assertGreater(pm.pace(40, place=.1)[0], pm.pace(40, place=.6)[0])


class Advice(unittest.TestCase):
    def test_week_amount_is_whole_lots(self):
        r = pm.advise(item(), board("UP", 4), TODAY)
        self.assertEqual(r["action"], "part")
        self.assertAlmostEqual(r["week_mt"] / pm.LOT_MT["CORN"] % 1, 0)
        self.assertIn("higher prices", r["reason"])

    def test_tonnes_priced_this_week_count(self):
        first = pm.advise(item(), board("UP", 4), TODAY)
        r = pm.advise(item(mt=5000 - first["week_mt"], priced_week=first["week_mt"]), board("UP", 4), TODAY)
        self.assertEqual((r["action"], r["title"]), ("wait", "Done for this week"))

    def test_past_or_near_date_is_urgent(self):
        for d in (TODAY, TODAY - dt.timedelta(days=3), TODAY + dt.timedelta(days=2)):
            r = pm.advise(item(date=d), board("DOWN", -5), TODAY)
            self.assertEqual((r["action"], r["week_mt"]), ("urgent", 5000.0))

    def test_missing_month_or_price_gives_no_plan(self):
        self.assertEqual(pm.advise(item(date=None), board(), TODAY)["action"], "month")
        self.assertEqual(pm.advise(item(price=None), board(), TODAY)["action"], "noprice")

    def test_old_or_wrong_signals_do_not_count(self):
        plain = pm.advise(item(), board(), TODAY)["share"]
        self.assertEqual(pm.advise(item(), board("UP", 5, reliability=20), TODAY)["share"], plain)
        self.assertEqual(pm.advise(item(), board("UP", 5, track={"hits": 8, "tested": 20}), TODAY)["share"], plain)
        self.assertGreater(pm.advise(item(), board("UP", 5, track={"hits": 14, "tested": 20}), TODAY)["share"], plain)

    def test_limits_are_ordered_and_cover_the_rest(self):
        r = pm.advise(item(), board(), TODAY)
        a, b, cap = r["limits"]
        self.assertTrue(b["level"] < a["level"] < 450 < cap["level"])
        self.assertAlmostEqual(a["qty_mt"] + b["qty_mt"], 5000 - r["week_mt"])
        self.assertAlmostEqual(cap["qty_mt"], 5000 - r["week_mt"])
        self.assertTrue(a["chance"] > b["chance"])

    def test_maximum_stops_at_the_break_even(self):
        r = pm.advise(item(breakeven=455.0), board(), TODAY)
        self.assertEqual(r["limits"][-1]["level"], 455.0)
        self.assertIn("local", r["limits"][-1]["why"])

    def test_dearer_than_local_is_said(self):
        r = pm.advise(item(breakeven=430.0), board(), TODAY)
        self.assertTrue(any("costs more than local" in t for _x, t in r["why"]))

    def test_report_and_holiday(self):
        ev = [dict(date=TODAY + dt.timedelta(days=1), name="WASDE", impact="High")]
        self.assertIn("Before 14 January", pm.advise(item(events=ev), board("UP", 4), TODAY)["when"])
        xmas = pm.advise(item(), board("UP", 4), dt.date(2026, 12, 23))
        self.assertIn("24 December", xmas["when"])

    def test_reason_never_contradicts_the_action(self):
        r = pm.advise(item(mt=12000.0), board("DOWN", -4), TODAY)
        self.assertGreater(r["week_mt"], 0)
        self.assertNotIn("less hurry", r["reason"])


class Numbers(unittest.TestCase):
    def test_break_even(self):
        saving = lambda x: 3 * (500 - x)
        self.assertAlmostEqual(pm.breakeven(saving(450), saving(495), 450, 495), 500)
        self.assertIsNone(pm.breakeven(None, 1, 450, 495))

    def test_touch_chance_matches_simulation(self):
        rnd, hits, n = random.Random(1), 0, 4000
        for _ in range(n):
            x = 0.0
            for _d in range(400):
                x += rnd.gauss(0, .012 / math.sqrt(20))
                if x <= -.03:
                    hits += 1
                    break
        self.assertAlmostEqual(pm.touch_chance(.03, .012, 20), hits / n, delta=.04)

    def test_roll_days_are_not_market_moves(self):
        d = dt.date(2027, 1, 1)
        self.assertEqual(pm.returns([(d, 400, "DEC-26"), (d, 440, "MAR-27")]), [0.0])

    def series(self, step):
        x, out, d = 100.0, [], dt.date(2024, 1, 1)
        for i in range(700):
            x = step(x, i)
            out.append((d + dt.timedelta(days=i), x, "M"))
        return out

    def test_replay_claims_nothing_on_a_random_walk(self):
        rnd = random.Random(5)
        r = pm.replay(self.series(lambda x, i: x * math.exp(rnd.gauss(0, .01))))
        self.assertLess(abs(r["saving_pct"]), 1.5)
        self.assertIn("chance", pm.replay_text(dict(r, clear=False)))

    def test_replay_finds_a_real_edge(self):
        r = pm.replay(self.series(lambda x, i: x * 1.002))      # a steady rise: pricing early is right
        self.assertGreater(r["saving_pct"], 0)

    def test_replay_needs_history(self):
        self.assertIsNone(pm.replay([(dt.date(2027, 1, 1), 1.0, "M")] * 50))


class NotInTheBrief(unittest.TestCase):
    def test_the_brief_leaves_the_plans_out(self):
        row = pm.advise(item(), board("UP", 4), TODAY)
        due = [dict(base="CORN", mt=q, month="MAR-27", date=TODAY + dt.timedelta(days=n), days=n, kind="Deadline")
               for q, n in ((1000.0, 11), (3000.0, 11), (4000.0, 28))]
        corn = dict(base="CORN", unpriced=8000.0, price=447.25, factor=0.3937, signals=[], bias="NEUTRAL", score=0)
        model = dict(today=TODAY, generated="", boards=[corn], contracts=[row], deadlines=due, fx={})
        text = repr(brief.compose(model, brief.facts(model)))
        self.assertNotIn(row["ref"], text)
        self.assertNotIn("plan", text)
        self.assertNotIn("next page", text)
        self.assertEqual(brief.step(corn, model), "Decide now on 4,000 MT (MAR-27). Only 11 days left.")


if __name__ == "__main__":
    unittest.main()
