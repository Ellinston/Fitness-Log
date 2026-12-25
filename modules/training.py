from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta

from core.models import DataError


LABELS = {"strength": "力量", "cardio": "有氧", "mixed": "混合", "rest": "休息", "missing": "未记录"}
SYMBOLS = {"strength": ("S", "cyan"), "cardio": ("C", "green"), "mixed": ("M", "magenta"),
           "rest": ("R", "yellow"), "missing": ("·", "dim")}


def month_bounds(month):
    try:
        start = date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise DataError("月份格式须为 YYYY-MM。") from exc
    return start, start.replace(day=monthrange(start.year, start.month)[1])


def training_days(records):
    by_day = defaultdict(set)
    for record in records:
        by_day[date.fromisoformat(record["date"])].add(record["category"])
    return {day: next(iter(kinds)) if len(kinds) == 1 else "mixed" for day, kinds in by_day.items()}


def summary(records):
    categories = Counter()
    muscles = defaultdict(set)
    for record in records:
        category = record["category"]
        categories[category] += 1
        for muscle in record.get("muscles", []):
            muscles[muscle].add(record["date"])
    return {
        "sessions": sum(categories[key] for key in ("strength", "cardio", "mixed")),
        "days": sum(category != "rest" for category in training_days(records).values()),
        "categories": categories,
        "muscles": {name: len(days) for name, days in muscles.items()},
    }


def streaks(records, end):
    states = training_days(records)
    lengths = {"training": 0, "rest": 0}
    current = 0
    previous = None
    previous_day = None
    for day, category in sorted(states.items()):
        status = "rest" if category == "rest" else "training"
        if previous != status or previous_day is None or day - previous_day != timedelta(days=1):
            current = 0
        current += 1
        lengths[status] = max(lengths[status], current)
        previous, previous_day = status, day
    return (previous, current, lengths) if previous_day == end else ("missing", 0, lengths)
