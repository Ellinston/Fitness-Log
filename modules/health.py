from core.config import local_now
from core.models import DataError
from modules.weight import METRIC_LABELS, ORIGINS


PROFILE_LABELS = {
    "established_on": "档案建立日期",
    "height_cm": "身高",
    "age_at_setup": "建档时年龄",
    "sex": "性别",
    "occupation": "身份",
    "food_environment": "饮食环境",
    "wearable": "穿戴设备",
    "preferences": "饮食偏好",
    "notes": "备注",
}


def describe_metric(key, metric):
    label, unit = METRIC_LABELS.get(key, (key, ""))
    value = str(metric["value"])
    if key in ("bmi", "bmi_reference"):
        value = f"{metric['value']:.1f}"
    unit = metric.get("unit") or unit
    origin = ORIGINS[metric["origin"]]
    if metric.get("source"):
        origin = f"{origin} · {metric['source']}"
    return label, f"{value} {unit}".strip(), origin


def record_measurement(db, weight_kg, bmi=None):
    now = local_now()
    records = db.records("profile")
    profile = records[0] if records else {}
    height_cm = profile.get("height_cm")
    record = {
        "type": "weight", "date": now.date().isoformat(), "time": now.strftime("%H:%M:%S"),
        "metrics": {"weight_kg": {"value": weight_kg, "origin": "measured"}},
    }
    if bmi is not None:
        record["metrics"]["bmi"] = {"value": bmi, "origin": "reported"}
    elif height_cm:
        if not 0.01 <= weight_kg <= 1000:
            raise DataError("体重必须在 0.01 至 1000 kg 之间。")
        record["height_cm"] = height_cm
        label = "按档案约略身高计算" if profile.get("height_approximate") else "按档案身高计算"
        record["metrics"]["bmi"] = {
            "value": round(weight_kg / (height_cm / 100) ** 2, 1),
            "origin": "calculated",
            "source": label,
        }
    return db.import_records([record])
