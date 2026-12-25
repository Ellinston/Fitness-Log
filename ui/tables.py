from rich.table import Table
from rich.text import Text

from modules.health import PROFILE_LABELS, describe_metric
from modules.nutrition import (
    CONFIDENCE_LABELS, MEAL_LABELS, NUTRIENTS, aggregate, energy_range, meal_value,
)
from modules.training import LABELS, summary
from modules.weight import METRIC_LABELS, MIN_WEIGHT_DAYS


def plain(console, message):
    console.print(str(message), markup=False, highlight=False)


def table(console, title, headers, rows, empty="暂无记录。"):
    if not rows:
        plain(console, empty)
        return
    result = Table(title=title, header_style="bold cyan")
    for header in headers:
        result.add_column(header)
    for row in rows:
        result.add_row(*(Text(str(cell)) for cell in row))
    console.print(result)


def display_number(value, precision=1):
    return "—" if value is None else f"{value:.{precision}f}".rstrip("0").rstrip(".")


def nutrients(get_value):
    return " / ".join(
        f"{label} {display_number(value)} {unit}"
        for key, (label, unit) in NUTRIENTS.items()
        if (value := get_value(key)) is not None
    ) or "暂无营养估算"


def energy_label(low, high):
    if low is None and high is None:
        return ""
    if low is None:
        return f"上限 {display_number(high)} kcal"
    if high is None:
        return f"下限 {display_number(low)} kcal"
    return f"{display_number(low)}–{display_number(high)} kcal"


def optional_details(data, labels):
    return " · ".join(f"{label} {data[key]}" for key, label in labels.items() if key in data)


def health_table(console, profiles, records):
    if profiles:
        profile = profiles[0]
        fields = [(label, profile[key]) for key, label in PROFILE_LABELS.items() if key in profile]
        if profile.get("height_cm"):
            fields = [
                (label, f"{'约 ' if profile.get('height_approximate') else ''}{value} cm"
                 if label == PROFILE_LABELS["height_cm"] else value)
                for label, value in fields
            ]
        table(console, f"身体档案 · {profile['id']}", ("字段", "档案"), fields)
        for goal in profile.get("goals", []):
            plain(console, f"• {goal}")
        if profile.get("activities"):
            plain(console, "其他运动  " + "、".join(profile["activities"]))
        if assessment := profile.get("body_assessment"):
            table(console, "体型评估 · 软件参考", ("指标", "参考值"), list(assessment["metrics"].items()))
            plain(console, f"{assessment['date']} · {assessment['source']}  {assessment.get('notes', '')}")
    else:
        plain(console, "尚未建立身体档案。")
    rows = []
    for record in records:
        metrics = record["metrics"]
        keys = dict.fromkeys((*METRIC_LABELS, *metrics))
        for key in (key for key in keys if key in metrics):
            label, value, origin = describe_metric(key, metrics[key])
            when = " ".join(filter(None, (record["date"], record.get("time"))))
            rows.append((when, record["id"], label, value, origin))
    table(console, "身体指标", ("时间", "ID", "指标", "数值", "来源"), rows)


def workout_table(console, records):
    rows = [
        (" ".join(filter(None, (record["date"], record.get("time")))),
         record["id"], record["name"], LABELS[record["category"]],
         "、".join(record.get("muscles", [])) or "—",
         optional_details(record, {"sets": "组", "reps": "次/组", "weight_kg": "kg",
                                   "duration_min": "分钟", "kcal": "kcal", "fatigue": "疲劳/10",
                                   "notes": "备注"}) or "—")
        for record in records
    ]
    table(console, "训练记录", ("时间", "ID", "运动", "类别", "肌群", "细节"), rows,
          empty="这个时段没有训练或休息记录。")


def workout_summary(console, stats, title="训练"):
    categories = stats["categories"]
    plain(console, f"{title}  {stats['sessions']} 条训练 / {stats['days']} 天  ·  "
          f"力量 {categories['strength']}  有氧 {categories['cardio']}  混合 {categories['mixed']}  "
          f"休息 {categories['rest']} 天")
    if stats["muscles"]:
        muscles = sorted(stats["muscles"].items(), key=lambda pair: (-pair[1], pair[0]))
        plain(console, "各肌群训练天数  " + " / ".join(f"{name} {days}" for name, days in muscles))


def _meal_summary(meal):
    confidence = CONFIDENCE_LABELS.get(meal.get("confidence"), "")
    fields = [
        nutrients(lambda key: meal_value(meal, key)), energy_label(*energy_range(meal)),
        f"置信度 {confidence}" if confidence else "",
        optional_details(meal, {"source": "来源", "uncertainty": "误差", "balance": "营养结构",
                                "next_meal": "下一餐", "notes": "备注"}),
    ]
    return "\n".join(field for field in fields if field)


def meal_table(console, meals):
    rows = []
    for meal in meals:
        foods = [
            " ".join(filter(None, (food["name"], food.get("portion"),
                                   f"约 {display_number(food['portion_g'])} g" if "portion_g" in food else "")))
            for food in meal["foods"]
        ]
        when = " ".join(filter(None, (meal["date"], meal.get("time"))))
        rows.append((when, meal["id"], MEAL_LABELS[meal["meal_type"]], "、".join(foods), _meal_summary(meal)))
    table(console, "饮食记录", ("时间", "ID", "餐别", "食物", "估算与建议"), rows, empty="没有饮食记录。")


def nutrition_summary(console, totals, count):
    if not count:
        plain(console, "饮食数据缺失。")
        return
    rows = []
    for key, (label, unit) in NUTRIENTS.items():
        value, known = totals[key]
        estimate = f"{display_number(value)} {unit}" if value is not None else "—"
        rows.append((label, estimate, f"{known}/{count}"))
    table(console, "已记录且可估算的摄入", ("指标", "已知小计", "有估算 / 记录餐次"), rows)


def food_table(console, foods, detailed):
    rows = [
        (food["name"], food.get("id", "—"), food["count"], food["last_date"] or "—",
         food.get("portion") or (f"{display_number(food['portion_g'])} g" if "portion_g" in food else "—"),
         nutrients(food.get), energy_label(food.get("kcal_min"), food.get("kcal_max")) or "—")
        for food in foods
    ]
    table(console, "个人食物库", ("食物", "资料 ID", "餐次", "最近食用", "参考分量", "参考营养", "热量范围"), rows)
    if detailed:
        labels = {"category": "分类", "venue": "地点", "cooking_method": "烹饪", "preference": "喜好",
                  "availability": "便利度", "source": "营养来源", "confidence": "置信度", "notes": "备注"}
        for food in foods:
            detail = optional_details(food | {"confidence": CONFIDENCE_LABELS.get(food.get("confidence"), "—")}, labels)
            if food["pairings"]:
                detail += " · 搭配 " + "、".join(food["pairings"])
            plain(console, f"{food['name']}  {detail}")


def report_summary(console, stats, start, end):
    plain(console, f"FitnessLab · {start} 至 {end} · {stats['period_days']} 天")
    count = stats["recent_weight_days"]
    plain(console, f"身体指标  有体重记录 {stats['weighing_days']} 天")
    if stats["recent_weight"] is None:
        plain(console, f"近七日有 {count} 天体重记录，满 {MIN_WEIGHT_DAYS} 天后显示七日均值。")
    else:
        plain(console, f"近七日平均体重 {stats['recent_weight']:.2f} kg，取自 {count} 天记录。")
    if stats["weight_change"] is not None:
        plain(console, f"较此前七日均值变化 {stats['weight_change']:+.2f} kg（此前 {stats['previous_weight_days']} 天有记录）。")
    else:
        plain(console, "最近两个七日区间的体重记录不足，暂缓比较。")
    workout_summary(console, stats["training"])
    status, length, longest = stats["streaks"]
    status_label = {"missing": "末日未记录", "training": f"连续训练 {length} 天", "rest": f"连续休息 {length} 天"}
    plain(console, f"{status_label[status]}  ·  区间最长训练 {longest['training']} 天、休息 {longest['rest']} 天"
          f"  ·  未记录 {stats['unlogged_training_days']} 天")
    plain(console, f"饮食  {stats['meal_days']}/{stats['period_days']} 天有日志，共 {stats['meal_count']} 餐次。")
    nutrition_summary(console, stats["nutrition"], stats["meal_count"])
