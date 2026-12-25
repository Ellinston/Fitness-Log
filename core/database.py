import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from core.config import local_now
from core.models import DataError, fingerprint, normalize, record_key, stable_json


DATABASE_VERSION = 1
CREATE_RECORDS = """
CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('weight', 'training', 'meal', 'food', 'profile')),
    day TEXT,
    time TEXT,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    fingerprint TEXT NOT NULL UNIQUE,
    record_key TEXT UNIQUE,
    CHECK (day IS NOT NULL OR kind IN ('food', 'profile'))
)
"""


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA secure_delete = ON")
            with self.transaction():
                version = self.connection.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, DATABASE_VERSION):
                    raise DataError(f"数据库版本 {version} 与此版本的 FitnessLab 不兼容。")
                if version == 0:
                    self.connection.execute(CREATE_RECORDS)
                    self.connection.execute(
                        "CREATE INDEX IF NOT EXISTS records_by_kind_day ON records (kind, day, time)"
                    )
                    self.connection.execute(f"PRAGMA user_version = {DATABASE_VERSION}")
        except BaseException:
            self.close()
            raise

    def close(self):
        self.connection.close()

    @contextmanager
    def transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise

    def records(self, kind=None, start=None, end=None, undated=False):
        clauses = []
        parameters = []
        if kind:
            clauses.append("kind = ?")
            parameters.append(kind)
        dates = []
        if start:
            dates.append("day >= ?")
            parameters.append(str(start))
        if end:
            dates.append("day <= ?")
            parameters.append(str(end))
        if dates:
            condition = " AND ".join(dates)
            if undated:
                condition = f"(day IS NULL OR ({condition}))"
            clauses.append(condition)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = self.connection.execute(
            "SELECT payload FROM records" + where
            + " ORDER BY day DESC, time DESC, created_at DESC, rowid DESC", parameters
        )
        return [json.loads(row["payload"]) for row in rows]

    def get(self, entry_id):
        row = self.connection.execute(
            "SELECT payload FROM records WHERE id = ?", (entry_id,)
        ).fetchone()
        if row is None:
            raise DataError(f"找不到记录 {entry_id}。")
        return json.loads(row["payload"])

    def check_conflicts(self, record, key, excluding_id=""):
        if key is not None:
            row = self.connection.execute(
                "SELECT id FROM records WHERE record_key = ? AND id <> ?", (key, excluding_id)
            ).fetchone()
            if row:
                raise DataError(f"已有同一档案、食物条目或休息日记录。请查阅并编辑 {row['id']}。")
        if record["type"] == "training":
            row = self.connection.execute(
                "SELECT id FROM records WHERE kind = 'training' AND day = ? AND id <> ? "
                "AND ((record_key IS NULL) = ?) LIMIT 1",
                (record["date"], excluding_id, record["category"] == "rest"),
            ).fetchone()
            if row:
                raise DataError(f"同一天已有互斥的休息或训练记录。请先核对 {row['id']}。")

    def import_records(self, raw_records):
        started_at = local_now()
        today = started_at.date().isoformat()
        added = duplicates = 0
        with self.transaction():
            for index, raw in enumerate(raw_records, start=1):
                try:
                    record = normalize(raw, today)
                    signature = fingerprint(record)
                    if "id" in record:
                        match = self.connection.execute(
                            "SELECT fingerprint FROM records WHERE id = ?", (record["id"],)
                        ).fetchone()
                        if match is not None and match["fingerprint"] != signature:
                            raise DataError(f"ID {record['id']} 已存在且内容不同。请使用 edit 修正。")
                    exists = self.connection.execute(
                        "SELECT 1 FROM records WHERE fingerprint = ?", (signature,)
                    ).fetchone()
                    if exists:
                        duplicates += 1
                        continue
                    key = record_key(record)
                    self.check_conflicts(record, key)
                    record.setdefault("id", uuid4().hex[:16])
                    self.connection.execute(
                        "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (record["id"], record["type"], record.get("date"), record.get("time"),
                         started_at.isoformat(timespec="seconds"), stable_json(record), signature, key),
                    )
                    added += 1
                except DataError as exc:
                    raise DataError(f"第 {index} 条记录：{exc} 本批次未写入。") from exc
        return added, duplicates

    def edit(self, entry_id, changes):
        if not isinstance(changes, dict) or changes.keys() & {"id", "type"}:
            raise DataError("编辑需要 JSON 对象，id 和 type 固定。")
        if "date" in changes and changes["date"] is None:
            raise DataError("已有记录的日期不能清空。")
        with self.transaction():
            merged = {key: value for key, value in (self.get(entry_id) | changes).items() if value is not None}
            record = normalize(merged, local_now().date().isoformat())
            signature = fingerprint(record)
            key = record_key(record)
            self.check_conflicts(record, key, entry_id)
            exists = self.connection.execute(
                "SELECT 1 FROM records WHERE fingerprint = ? AND id <> ?", (signature, entry_id)
            ).fetchone()
            if exists:
                raise DataError("修改后的内容与另一条记录相同。")
            self.connection.execute(
                "UPDATE records SET day = ?, time = ?, payload = ?, fingerprint = ?, record_key = ? WHERE id = ?",
                (record.get("date"), record.get("time"), stable_json(record), signature, key, entry_id),
            )
        return record

    def delete(self, entry_id):
        with self.transaction():
            if not self.connection.execute("DELETE FROM records WHERE id = ?", (entry_id,)).rowcount:
                raise DataError(f"找不到记录 {entry_id}。")

    def backup(self, output):
        with closing(sqlite3.connect(output)) as target:
            self.connection.backup(target)
