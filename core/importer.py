import csv
import errno
import io
import json
import os
import shutil
import tempfile
from pathlib import Path

from core.models import DataError, stable_json


CSV_COLUMNS = ("id", "type", "date", "name", "record_json")


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DataError(f"JSON 字段 {key} 重复。")
        result[key] = value
    return result


def reject_constant(_value):
    raise DataError("JSON 数值须为有限数。")


def parse_json(text):
    text = text.strip().lstrip("\ufeff").strip()
    lines = text.splitlines()
    if len(lines) >= 3 and lines[0].lower() in ("```json", "```") and lines[-1] == "```":
        text = "\n".join(lines[1:-1])
    try:
        return json.loads(text, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    except json.JSONDecodeError as exc:
        raise DataError(f"JSON 格式错误，行 {exc.lineno}，列 {exc.colno}。") from exc
    except (RecursionError, ValueError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError("JSON 嵌套过深或包含超出范围的数字。") from exc


def unpack(value):
    if isinstance(value, dict) and ("schema_version" in value or "records" in value):
        if (
            set(value) != {"schema_version", "records"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or not isinstance(value["records"], list)
        ):
            raise DataError("批次格式需要 schema_version 为 1 和 records 数组。")
        return value["records"]
    return value if isinstance(value, list) else [value]


def read_exchange(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() != ".csv":
        return unpack(parse_json(text))
    # Large meals may exceed the default CSV field limit.
    csv.field_size_limit(max(csv.field_size_limit(), len(text)))
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames or reader.fieldnames.count("record_json") != 1:
        raise DataError("CSV 必须包含唯一的 record_json 列。")
    records = []
    for row in reader:
        if not row.get("record_json"):
            raise DataError(f"CSV 第 {reader.line_num} 行缺少 record_json。")
        records.append(parse_json(row["record_json"]))
    return records


def csv_safe(value):
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\n", "\r")):
        return "'" + value
    return value


def exchange_text(records, suffix):
    if suffix == ".json":
        return json.dumps(
            {"schema_version": 1, "records": records}, ensure_ascii=False, indent=2, allow_nan=False
        ) + "\n"
    if suffix == ".csv":
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(CSV_COLUMNS)
        for record in records:
            columns = [csv_safe(record.get(key, "")) for key in CSV_COLUMNS[:-1]]
            writer.writerow([*columns, stable_json(record)])
        return "\ufeff" + buffer.getvalue()
    raise DataError("导出文件扩展名须为 .json 或 .csv。")


def publish_file(path: Path, write):
    """Publish a complete local file, keeping any existing destination intact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".fitnesslab-", dir=path.parent) as scratch:
        staged = Path(scratch) / path.name
        write(staged)
        try:
            if os.name == "nt":
                staged.rename(path)
            else:
                os.link(staged, path)
        except OSError as exc:
            # Windows AppContainer temporary folders can reject rename even on the same volume.
            unsupported = getattr(exc, "winerror", None) in (50, 650) or exc.errno in (
                errno.ENOSYS, errno.ENOTSUP,
            )
            if not unsupported:
                raise
            destination = path.open("xb")
            try:
                with destination, staged.open("rb") as source:
                    shutil.copyfileobj(source, destination)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
