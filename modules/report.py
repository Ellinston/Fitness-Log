from datetime import timedelta

from modules.nutrition import aggregate, by_date
from modules.training import streaks, summary, training_days
from modules.weight import daily_weights, window_average


def summarize(weights, training, meals, start, end):
    weight_days = daily_weights(weights)
    recent, recent_count = window_average(weight_days, end)
    previous, previous_count = window_average(weight_days, end - timedelta(days=7))
    statuses = training_days(training)
    return {
        "period_days": (end - start).days + 1,
        "weighing_days": sum(start <= day <= end for day in weight_days),
        "recent_weight": recent,
        "recent_weight_days": recent_count,
        "weight_change": recent - previous if recent is not None and previous is not None else None,
        "previous_weight_days": previous_count,
        "training": summary(training),
        "streaks": streaks(training, end),
        "rest_days": sum(status == "rest" for status in statuses.values()),
        "unlogged_training_days": (end - start).days + 1 - len(statuses),
        "meal_days": len(by_date(meals)),
        "meal_count": len(meals),
        "nutrition": aggregate(meals),
    }
