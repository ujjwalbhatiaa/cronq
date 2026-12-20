"""Tests for cronq. Run with: python3 -m pytest -q  (or unittest)."""

import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cronq import CronError, parse  # noqa: E402


class TestParsing(unittest.TestCase):
    def test_wildcard_matches_everything(self):
        cron = parse("* * * * *")
        self.assertEqual(cron.minutes, frozenset(range(60)))
        self.assertEqual(cron.hours, frozenset(range(24)))
        self.assertTrue(cron.matches(datetime(2026, 12, 20, 13, 37)))

    def test_single_values(self):
        cron = parse("30 9 15 6 3")
        self.assertEqual(cron.minutes, frozenset({30}))
        self.assertEqual(cron.hours, frozenset({9}))
        self.assertEqual(cron.days_of_month, frozenset({15}))
        self.assertEqual(cron.months, frozenset({6}))
        self.assertEqual(cron.days_of_week, frozenset({3}))

    def test_lists(self):
        cron = parse("0,15,30,45 * * * *")
        self.assertEqual(cron.minutes, frozenset({0, 15, 30, 45}))

    def test_ranges(self):
        cron = parse("0 9-17 * * *")
        self.assertEqual(cron.hours, frozenset(range(9, 18)))

    def test_steps_over_wildcard(self):
        cron = parse("*/15 * * * *")
        self.assertEqual(cron.minutes, frozenset({0, 15, 30, 45}))

    def test_steps_over_range(self):
        cron = parse("0 9-17/2 * * *")
        self.assertEqual(cron.hours, frozenset({9, 11, 13, 15, 17}))

    def test_step_from_single_value(self):
        # "5/20" means starting at 5, every 20 minutes.
        cron = parse("5/20 * * * *")
        self.assertEqual(cron.minutes, frozenset({5, 25, 45}))

    def test_month_names(self):
        cron = parse("0 0 1 JAN,JUN,DEC *")
        self.assertEqual(cron.months, frozenset({1, 6, 12}))

    def test_day_of_week_names_and_range(self):
        cron = parse("0 9 * * MON-FRI")
        self.assertEqual(cron.days_of_week, frozenset({1, 2, 3, 4, 5}))

    def test_names_are_case_insensitive(self):
        cron = parse("0 9 * jan mon")
        self.assertEqual(cron.months, frozenset({1}))
        self.assertEqual(cron.days_of_week, frozenset({1}))

    def test_sunday_as_zero_and_seven(self):
        self.assertEqual(parse("0 0 * * 0").days_of_week, frozenset({0}))
        self.assertEqual(parse("0 0 * * 7").days_of_week, frozenset({0}))
        self.assertEqual(parse("0 0 * * SUN").days_of_week, frozenset({0}))

    def test_extra_whitespace_is_tolerated(self):
        cron = parse("  0   9  * *  MON  ")
        self.assertEqual(cron.expression, "0 9 * * MON")


class TestValidation(unittest.TestCase):
    def test_wrong_field_count(self):
        for expr in ("* * * *", "* * * * * *", ""):
            with self.assertRaises(CronError):
                parse(expr)

    def test_out_of_range_values(self):
        for expr in ("60 * * * *", "* 24 * * *", "* * 0 * *",
                     "* * 32 * *", "* * * 13 *", "* * * * 8"):
            with self.assertRaises(CronError, msg=expr):
                parse(expr)

    def test_reversed_range(self):
        with self.assertRaises(CronError):
            parse("0 17-9 * * *")

    def test_zero_and_negative_steps(self):
        with self.assertRaises(CronError):
            parse("*/0 * * * *")
        with self.assertRaises(CronError):
            parse("*/-5 * * * *")

    def test_non_numeric_step(self):
        with self.assertRaises(CronError):
            parse("*/x * * * *")

    def test_unknown_names(self):
        with self.assertRaises(CronError):
            parse("0 0 * FOO *")
        with self.assertRaises(CronError):
            parse("0 0 * * FUNDAY")

    def test_empty_list_item(self):
        with self.assertRaises(CronError):
            parse("0,,30 * * * *")

    def test_garbage_field(self):
        with self.assertRaises(CronError):
            parse("soon * * * *")


class TestMatching(unittest.TestCase):
    def test_weekday_schedule(self):
        cron = parse("0 9 * * MON-FRI")
        # 2026-12-21 is a Monday; 2026-12-20 is a Sunday.
        self.assertTrue(cron.matches(datetime(2026, 12, 21, 9, 0)))
        self.assertFalse(cron.matches(datetime(2026, 12, 20, 9, 0)))
        self.assertFalse(cron.matches(datetime(2026, 12, 21, 9, 1)))

    def test_dom_and_dow_both_restricted_means_or(self):
        # Classic cron: "1st of the month OR Monday".
        cron = parse("0 0 1 * MON")
        self.assertTrue(cron.matches(datetime(2026, 12, 21, 0, 0)))   # Monday
        self.assertTrue(cron.matches(datetime(2027, 1, 1, 0, 0)))     # 1st (Fri)
        self.assertFalse(cron.matches(datetime(2026, 12, 22, 0, 0)))  # neither


class TestNextRuns(unittest.TestCase):
    def test_every_fifteen_minutes(self):
        cron = parse("*/15 * * * *")
        runs = cron.next_runs(datetime(2026, 12, 20, 10, 7), 4)
        self.assertEqual(runs, [
            datetime(2026, 12, 20, 10, 15),
            datetime(2026, 12, 20, 10, 30),
            datetime(2026, 12, 20, 10, 45),
            datetime(2026, 12, 20, 11, 0),
        ])

    def test_next_run_is_strictly_after_start(self):
        cron = parse("0 9 * * *")
        runs = cron.next_runs(datetime(2026, 12, 20, 9, 0), 1)
        self.assertEqual(runs, [datetime(2026, 12, 21, 9, 0)])

    def test_weekday_morning_skips_weekend(self):
        cron = parse("0 9 * * MON-FRI")
        # Friday 2026-12-18 10:00 -> next is Monday 2026-12-21 09:00.
        runs = cron.next_runs(datetime(2026, 12, 18, 10, 0), 2)
        self.assertEqual(runs, [
            datetime(2026, 12, 21, 9, 0),
            datetime(2026, 12, 22, 9, 0),
        ])

    def test_month_and_day_schedule(self):
        cron = parse("0 0 1 JAN *")
        runs = cron.next_runs(datetime(2026, 6, 15, 12, 0), 2)
        self.assertEqual(runs, [
            datetime(2027, 1, 1, 0, 0),
            datetime(2028, 1, 1, 0, 0),
        ])

    def test_leap_day(self):
        cron = parse("0 12 29 2 *")
        runs = cron.next_runs(datetime(2026, 3, 1), 1)
        self.assertEqual(runs, [datetime(2028, 2, 29, 12, 0)])

    def test_impossible_date_raises(self):
        cron = parse("0 0 31 2 *")  # February 31 never happens.
        with self.assertRaises(CronError):
            cron.next_runs(datetime(2026, 1, 1), 1)

    def test_zero_count_returns_empty(self):
        self.assertEqual(parse("* * * * *").next_runs(datetime(2026, 1, 1), 0), [])

    def test_seconds_are_zeroed(self):
        cron = parse("* * * * *")
        runs = cron.next_runs(datetime(2026, 12, 20, 10, 7, 45), 1)
        self.assertEqual(runs, [datetime(2026, 12, 20, 10, 8, 0)])


class TestExplain(unittest.TestCase):
    def test_every_minute(self):
        self.assertEqual(parse("* * * * *").explain(),
                         "Every minute, every day.")

    def test_weekday_business_hours(self):
        text = parse("*/15 9-17 * * MON-FRI").explain()
        self.assertIn("Every 15 minutes", text)
        self.assertIn("Monday", text)
        self.assertIn("Friday", text)

    def test_fixed_time_with_month_name(self):
        text = parse("0 9 1 JAN *").explain()
        self.assertIn("09:00", text)
        self.assertIn("January", text)

    def test_explain_ends_with_period(self):
        self.assertTrue(parse("30 2 * * SUN").explain().endswith("."))


if __name__ == "__main__":
    unittest.main()
