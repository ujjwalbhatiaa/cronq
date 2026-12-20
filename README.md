# cronq

A small, dependency-free Python CLI that parses 5-field cron expressions,
explains them in plain English, validates every field, and computes the
next run times from any given datetime.

No third-party packages — just the Python 3.10+ standard library.

## What it does

- **Parse** standard 5-field cron expressions:
  `minute hour day-of-month month day-of-week`
- **Validate** ranges, steps, lists, and names, with clear error messages
  (for example, `60 * * * *` reports that minute 60 is out of range).
- **Explain** a schedule in plain English.
- **Compute** the next N run times after a given datetime, including
  leap-day schedules like `0 12 29 2 *`.

Supported syntax in every field:

| Syntax    | Meaning                                  |
| --------- | ---------------------------------------- |
| `*`       | every value                              |
| `5`       | a single value                           |
| `1,15,30` | a list of values                         |
| `9-17`    | a range                                  |
| `*/15`    | every 15, across the full range          |
| `9-17/2`  | every 2, within a range                  |
| `5/20`    | starting at 5, then every 20             |
| `JAN`     | month names (`JAN`-`DEC`)                |
| `MON-FRI` | day-of-week names (`SUN`-`SAT`)          |

Day-of-week accepts both `0` and `7` for Sunday. When both day-of-month
and day-of-week are restricted, cronq follows the classic cron rule: the
job runs when **either** field matches.

## Usage

Explain a schedule and show its next five runs:

```bash
python3 cronq.py "*/15 9-17 * * MON-FRI"
```

```text
Every 15 minutes past hours 9 through 17, on Monday, Tuesday, Wednesday, Thursday and Friday.
Next 5 run(s) after 2026-12-20T10:07:
  2026-12-21 09:00  (Mon)
  2026-12-21 09:15  (Mon)
  ...
```

Start from a specific datetime and ask for more runs:

```bash
python3 cronq.py "0 9 1 JAN *" --from 2026-12-20T00:00 --next 3
```

Only explain, without computing run times:

```bash
python3 cronq.py "30 2 * * SUN" --explain-only
```

Invalid expressions exit with status 2 and a specific error:

```bash
$ python3 cronq.py "60 * * * *"
error: minute: 60 is out of range (0-59)
```

### Options

| Option           | Description                                          |
| ---------------- | ---------------------------------------------------- |
| `-n`, `--next N` | How many upcoming run times to print (default: 5)    |
| `--from DATETIME`| Start from this ISO datetime instead of now          |
| `--explain-only` | Print only the plain-English explanation             |

## Use as a library

```python
from datetime import datetime
from cronq import parse

cron = parse("0 9 * * MON-FRI")
print(cron.explain())
print(cron.next_runs(datetime(2026, 12, 20, 10, 0), 3))
print(cron.matches(datetime(2026, 12, 21, 9, 0)))  # True
```

## Running the tests

```bash
python3 -m pytest -q
```

or, with no extra tooling at all:

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
