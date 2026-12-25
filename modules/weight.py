from collections import defaultdict
from datetime import date, timedelta
from statistics import mean


METRIC_LABELS = {
    "weight_kg": ("体重", "kg"),
    "bmi": ("BMI", ""),
    "bmi_reference": ("BMI（软件参考）", ""),
    "body_fat_pct": ("体脂率", "%"),
    "skeletal_muscle_pct": ("骨骼肌率", "%"),
    "skeletal_muscle_kg": ("骨骼肌量", "kg"),
    "muscle_mass_kg": ("肌肉量", "kg"),
    "lean_mass_kg": ("去脂体重", "kg"),
    "subcutaneous_fat_pct": ("皮下脂肪率", "%"),
    "visceral_fat_level": ("内脏脂肪等级", "级"),
    "waist_cm": ("腰围", "cm"),
    "hip_cm": ("臀围", "cm"),
    "arm_cm": ("臂围", "cm"),
    "bmr_kcal": ("基础代谢", "kcal/日"),
}
ORIGINS = {
    "measured": "实测",
    "reported": "用户报告",
    "calculated": "计算值",
    "software_reference": "软件参考",
}
MIN_WEIGHT_DAYS = 3


def daily_weights(records):
    by_day = defaultdict(list)
    for record in records:
        metric = record["metrics"].get("weight_kg")
        if metric is not None and metric["origin"] in ("measured", "reported"):
            by_day[date.fromisoformat(record["date"])].append(metric["value"])
    return {day: mean(values) for day, values in sorted(by_day.items())}


def window_average(weights, end):
    values = [weights[day] for offset in range(7) if (day := end - timedelta(days=offset)) in weights]
    count = len(values)
    return (mean(values) if count >= MIN_WEIGHT_DAYS else None), count


def trend_data(records):
    weights = daily_weights(records)
    rolling = {}
    for day in weights:
        average, _ = window_average(weights, day)
        if average is not None:
            rolling[day] = average
    bmi = [
        (date.fromisoformat(record["date"]), metric["value"], metric["origin"])
        for record in reversed(records)
        if (metric := record["metrics"].get("bmi")) is not None
    ]
    return weights, rolling, bmi
