import hashlib
import json
import math
import unicodedata

from jsonschema import Draft202012Validator, FormatChecker

from core.config import SCHEMA


class DataError(ValueError):
    """An actionable error in a record or command."""


SCHEMA_DEFS = json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]
RECORD_TYPES = ("weight", "training", "meal", "food", "profile")
VALIDATORS = {
    kind: Draft202012Validator(
        {"$defs": SCHEMA_DEFS, "$ref": f"#/$defs/{kind}"},
        format_checker=FormatChecker(),
    )
    for kind in RECORD_TYPES
}


def stable_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def name_key(name):
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def finite_numbers(value):
    if isinstance(value, dict):
        for key, field in value.items():
            finite_numbers(key)
            finite_numbers(field)
    elif isinstance(value, list):
        for item in value:
            finite_numbers(item)
    elif isinstance(value, (int, float)):
        try:
            if math.isfinite(value):
                return
        except OverflowError:
            pass
        raise DataError("数值超出可处理范围。")
    elif isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise DataError("文本包含无效的 Unicode 字符。") from exc


def validate_ranges(record):
    low = record.get("kcal_min")
    high = record.get("kcal_max")
    point = record.get("kcal")
    if low is not None and high is not None and low > high:
        raise DataError("kcal_min 必须小于或等于 kcal_max。")
    if point is not None and (
        (low is not None and point < low) or (high is not None and point > high)
    ):
        raise DataError("kcal 必须落在提供的热量区间内。")


def normalize(raw, today):
    if not isinstance(raw, dict):
        raise DataError("每条记录必须是 JSON 对象。")
    kind = raw.get("type")
    if not isinstance(kind, str) or kind not in VALIDATORS:
        raise DataError("type 须为 weight、training、meal、food 或 profile。")
    finite_numbers(raw)
    issue = next(VALIDATORS[kind].iter_errors(raw), None)
    if issue:
        location = ".".join(map(str, issue.absolute_path)) or kind
        if issue.validator == "required":
            missing = ", ".join(sorted(set(issue.validator_value) - issue.instance.keys()))
            raise DataError(f"{location} 缺少必填字段 {missing}。")
        if issue.validator == "additionalProperties":
            raise DataError(f"{location} 包含 Schema 未定义的字段。")
        # Avoid echoing private values when displaying a schema error.
        raise DataError(f"{location} 未通过校验（{issue.validator}），请参照交换 Schema。")
    record = {key: value for key, value in raw.items() if value is not None}
    if kind in ("weight", "training", "meal"):
        record.setdefault("date", today)
        if record.get("time", "").endswith(":00") and len(record["time"]) == 8:
            record["time"] = record["time"][:5]
    if kind == "training":
        if record["category"] == "rest":
            exercise_fields = {"sets", "reps", "weight_kg", "duration_min", "kcal"}
            if exercise_fields.intersection(record) or record.get("muscles"):
                raise DataError("休息日请省略肌群、组次、重量、运动时长和热量。")
        if "muscles" in record:
            record["muscles"] = sorted(record["muscles"], key=name_key)
            if not record["muscles"]:
                del record["muscles"]
    if kind in ("meal", "food"):
        validate_ranges(record)
        if kind == "meal":
            record["foods"] = []
            for index, item in enumerate(raw["foods"], start=1):
                item = {key: value for key, value in item.items() if value is not None}
                try:
                    validate_ranges(item)
                except DataError as exc:
                    raise DataError(f"第 {index} 项食物：{exc}") from exc
                record["foods"].append(item)
    return record


def fingerprint(record):
    def canonical(value):
        if isinstance(value, dict):
            return {key: canonical(field) for key, field in value.items() if field is not None}
        if isinstance(value, list):
            return [canonical(item) for item in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    payload = canonical({key: value for key, value in record.items() if key != "id"})
    return hashlib.sha256(stable_json(payload).encode("utf-8")).hexdigest()


def record_key(record):
    kind = record["type"]
    if kind == "profile":
        return "profile"
    if kind == "food":
        return f'food:{name_key(record["name"])}'
    if kind == "training" and record["category"] == "rest":
        return f'rest:{record["date"]}'
    return None
