from collections import defaultdict


NUTRIENTS = {
    "kcal": ("热量", "kcal"),
    "protein_g": ("蛋白质", "g"),
    "carbs_g": ("碳水", "g"),
    "fat_g": ("脂肪", "g"),
    "fiber_g": ("膳食纤维", "g"),
    "vegetables_g": ("蔬菜", "g"),
}
MEAL_LABELS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐", "drink": "饮料"}
CONFIDENCE_LABELS = {"low": "低", "medium": "中", "high": "高"}


def meal_value(meal, key):
    if key in meal:
        return meal[key]
    items = [food.get(key) for food in meal["foods"]]
    return sum(items) if all(value is not None for value in items) else None


def energy_range(meal):
    if "kcal_min" in meal or "kcal_max" in meal:
        low, high = meal.get("kcal_min"), meal.get("kcal_max")
    else:
        low, high = (meal_value(meal, key) for key in ("kcal_min", "kcal_max"))
    point = meal_value(meal, "kcal")
    if low is not None and high is not None and low > high:
        return None, None
    if point is not None:
        if (low is not None and low > point) or (high is not None and high < point):
            return None, None
    return low, high


def aggregate(meals):
    totals = {}
    for key in NUTRIENTS:
        values = [value for meal in meals if (value := meal_value(meal, key)) is not None]
        totals[key] = (sum(values) if values else None, len(values))
    return totals


def by_date(meals):
    results = defaultdict(list)
    for meal in meals:
        results[meal["date"]].append(meal)
    return dict(results)
