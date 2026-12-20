#!/usr/bin/env python3
"""cronq - parse, explain, validate, and schedule 5-field cron expressions.

A small, dependency-free command-line tool.

Examples:
    python3 cronq.py "*/15 9-17 * * MON-FRI"
    python3 cronq.py "0 9 1 JAN *" --next 3
    python3 cronq.py "30 2 * * SUN" --from 2026-12-20T00:00 --next 5

Cron field order:
    minute hour day-of-month month day-of-week

Each field supports:
    *            every value
    5            a single value
    1,15,30      a list
    9-17         a range
    */15         a step over the full range
    9-17/2       a step over a range
    JAN, MON     three-letter names for month / day-of-week fields
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta

MONTH_NAMES = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}
DOW_NAMES = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6,
}
MONTH_LABELS = ["", "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
DOW_LABELS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday",
              "Friday", "Saturday"]


@dataclass(frozen=True)
class FieldSpec:
    name: str
    low: int
    high: int
    names: dict | None = None


FIELDS = (
    FieldSpec("minute", 0, 59),
    FieldSpec("hour", 0, 23),
    FieldSpec("day-of-month", 1, 31),
    FieldSpec("month", 1, 12, MONTH_NAMES),
    # 7 is accepted as an alias for Sunday (0), as in classic cron.
    FieldSpec("day-of-week", 0, 7, DOW_NAMES),
)


class CronError(ValueError):
    """Raised when a cron expression is invalid."""


def _parse_value(token: str, spec: FieldSpec) -> int:
    token = token.strip().upper()
    if not token:
        raise CronError(f"{spec.name}: empty value")
    if spec.names and token in spec.names:
        return spec.names[token]
    if token.isalpha():
        hint = ""
        if spec.names:
            hint = f" (valid names: {', '.join(spec.names)})"
        raise CronError(f"{spec.name}: unknown name {token!r}{hint}")
    try:
        value = int(token)
    except ValueError:
        raise CronError(f"{spec.name}: {token!r} is not a number") from None
    if not spec.low <= value <= spec.high:
        raise CronError(
            f"{spec.name}: {value} is out of range ({spec.low}-{spec.high})"
        )
    return value


def parse_field(text: str, spec: FieldSpec) -> frozenset:
    """Parse one cron field into the set of values it matches."""
    text = text.strip()
    if not text:
        raise CronError(f"{spec.name}: field is empty")

    values = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            raise CronError(f"{spec.name}: empty item in list {text!r}")

        # Split off an optional /step suffix.
        if "/" in part:
            base, _, step_text = part.partition("/")
            if not step_text or "/" in step_text:
                raise CronError(f"{spec.name}: malformed step in {part!r}")
            try:
                step = int(step_text)
            except ValueError:
                raise CronError(
                    f"{spec.name}: step {step_text!r} is not a number"
                ) from None
            if step <= 0:
                raise CronError(f"{spec.name}: step must be positive, got {step}")
        else:
            base, step = part, 1

        if base == "*":
            start, end = spec.low, spec.high
            # For day-of-week, "*" means 0-6; 7 is only an alias for 0.
            if spec.name == "day-of-week":
                end = 6
        elif "-" in base:
            lo_text, _, hi_text = base.partition("-")
            if not lo_text or not hi_text or "-" in hi_text:
                raise CronError(f"{spec.name}: malformed range {base!r}")
            start = _parse_value(lo_text, spec)
            end = _parse_value(hi_text, spec)
            if start > end:
                raise CronError(
                    f"{spec.name}: range start {start} is after range end {end}"
                )
        else:
            if "/" in part:
                # "5/15" means "starting at 5, every 15" in classic cron.
                start = _parse_value(base, spec)
                end = 6 if spec.name == "day-of-week" else spec.high
            else:
                start = end = _parse_value(base, spec)

        for value in range(start, end + 1, step):
            # Normalise Sunday: 7 -> 0.
            if spec.name == "day-of-week" and value == 7:
                value = 0
            values.add(value)

    if not values:
        raise CronError(f"{spec.name}: {text!r} matches no values")
    return frozenset(values)


class CronExpression:
    """A parsed, validated 5-field cron expression."""

    def __init__(self, expression: str):
        if not isinstance(expression, str) or not expression.strip():
            raise CronError("expression is empty")
        parts = expression.split()
        if len(parts) != 5:
            raise CronError(
                f"expected 5 fields (minute hour day-of-month month "
                f"day-of-week), got {len(parts)}: {expression!r}"
            )
        self.expression = " ".join(parts)
        self.raw = parts
        parsed = [parse_field(text, spec) for text, spec in zip(parts, FIELDS)]
        (self.minutes, self.hours, self.days_of_month,
         self.months, self.days_of_week) = parsed

    # -- matching ---------------------------------------------------------
    def _day_matches(self, when: datetime) -> bool:
        if when.month not in self.months:
            return False
        dom_match = when.day in self.days_of_month
        # Python: Monday=0..Sunday=6. Cron: Sunday=0..Saturday=6.
        cron_dow = (when.weekday() + 1) % 7
        dow_match = cron_dow in self.days_of_week
        dom_restricted = self.days_of_month != frozenset(range(1, 32))
        dow_restricted = self.days_of_week != frozenset(range(0, 7))
        # Classic cron rule: if both day fields are restricted, either
        # one matching is enough; otherwise both must match.
        if dom_restricted and dow_restricted:
            return dom_match or dow_match
        return dom_match and dow_match

    def matches(self, when: datetime) -> bool:
        """Return True if the expression fires at `when` (minute precision)."""
        return (
            when.minute in self.minutes
            and when.hour in self.hours
            and self._day_matches(when)
        )

    # -- scheduling -------------------------------------------------------
    def next_runs(self, start: datetime, count: int = 5) -> list:
        """Return the next `count` run times strictly after `start`.

        Results are at minute precision (seconds/microseconds are zero).
        Searches up to about 8 years ahead, which covers leap-day
        schedules such as ``0 0 29 2 *``.
        """
        if count < 0:
            raise CronError("count must not be negative")
        if count == 0:
            return []

        hours = sorted(self.hours)
        minutes = sorted(self.minutes)
        results = []

        # Start searching on the day containing `start`.
        day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        # ~8 years of days, enough for any valid 5-field schedule.
        for _ in range(366 * 8 + 2):
            if self._day_matches(day):
                for hour in hours:
                    for minute in minutes:
                        candidate = day.replace(hour=hour, minute=minute)
                        if candidate > start:
                            results.append(candidate)
                            if len(results) == count:
                                return results
            day += timedelta(days=1)

        raise CronError(
            f"no run time found within 8 years after {start.isoformat()} "
            f"for {self.expression!r} (the date may never occur, "
            f"e.g. February 31)"
        )

    def next_run(self, start: datetime) -> datetime:
        return self.next_runs(start, 1)[0]

    # -- explanation ------------------------------------------------------
    def explain(self) -> str:
        """Return a plain-English explanation of the schedule."""
        minute_part = _describe_time(self.raw[0], self.minutes, "minute")
        hour_part = _describe_time(self.raw[1], self.hours, "hour")

        if self.raw[0] == "*" and self.raw[1] == "*":
            time_part = "every minute"
        elif self.raw[1] == "*" and "/" in self.raw[0] and self.raw[0].startswith("*"):
            time_part = minute_part
        elif len(self.minutes) == 1 and len(self.hours) == 1:
            time_part = (
                f"at {next(iter(self.hours)):02d}:{next(iter(self.minutes)):02d}"
            )
        elif self.raw[0] == "*":
            time_part = f"every minute of {hour_part}"
        else:
            time_part = f"{minute_part} past {hour_part}"

        day_part = self._describe_days()
        month_part = _describe_months(self.raw[3], self.months)

        pieces = [time_part]
        if day_part:
            pieces.append(day_part)
        if month_part:
            pieces.append(month_part)
        sentence = ", ".join(pieces)
        return sentence[0].upper() + sentence[1:] + "."

    def _describe_days(self) -> str:
        dom_restricted = self.days_of_month != frozenset(range(1, 32))
        dow_restricted = self.days_of_week != frozenset(range(0, 7))

        dom_text = ""
        if dom_restricted:
            days = ", ".join(str(d) for d in sorted(self.days_of_month))
            dom_text = f"on day {days} of the month"

        dow_text = ""
        if dow_restricted:
            names = [DOW_LABELS[d] for d in sorted(self.days_of_week)]
            dow_text = "on " + _join_words(names)

        if dom_text and dow_text:
            # Both restricted: classic cron fires when either matches.
            return f"{dom_text} or {dow_text} (whichever matches)"
        return dom_text or dow_text or "every day"


def _join_words(items: list) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def _describe_time(raw: str, values: frozenset, unit: str) -> str:
    if raw == "*":
        return f"every {unit}"
    if raw.startswith("*/"):
        return f"every {raw[2:]} {unit}s"
    if "-" in raw and "," not in raw:
        lo, hi = raw.split("/", 1)[0].split("-", 1)
        text = f"{unit}s {lo} through {hi}"
        if "/" in raw:
            text += f", every {raw.split('/', 1)[1]} {unit}s"
        return text
    listed = ", ".join(str(v) for v in sorted(values))
    return f"{unit} {listed}"


def _describe_months(raw: str, months: frozenset) -> str:
    if months == frozenset(range(1, 13)):
        return ""
    names = [MONTH_LABELS[m] for m in sorted(months)]
    return "in " + _join_words(names)


def parse(expression: str) -> CronExpression:
    """Parse and validate a cron expression."""
    return CronExpression(expression)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="cronq",
        description="Parse, explain, and schedule a 5-field cron expression.",
    )
    parser.add_argument(
        "expression",
        help='cron expression, e.g. "*/15 9-17 * * MON-FRI"',
    )
    parser.add_argument(
        "-n", "--next", type=int, default=5, metavar="N",
        help="how many upcoming run times to print (default: 5)",
    )
    parser.add_argument(
        "--from", dest="start", default=None, metavar="DATETIME",
        help="start from this ISO datetime instead of now, "
             "e.g. 2026-12-20T00:00",
    )
    parser.add_argument(
        "--explain-only", action="store_true",
        help="only print the plain-English explanation",
    )
    args = parser.parse_args(argv)

    try:
        cron = parse(args.expression)
    except CronError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(cron.explain())
    if args.explain_only:
        return 0

    if args.start:
        try:
            start = datetime.fromisoformat(args.start)
        except ValueError:
            print(f"error: --from {args.start!r} is not an ISO datetime",
                  file=sys.stderr)
            return 2
    else:
        start = datetime.now()

    try:
        runs = cron.next_runs(start, args.next)
    except CronError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if runs:
        print(f"Next {len(runs)} run(s) after {start.isoformat(timespec='minutes')}:")
        for run in runs:
            print(f"  {run.strftime('%Y-%m-%d %H:%M')}  ({run.strftime('%a')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
