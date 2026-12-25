import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator

from core.config import ROOT, SCHEMA, local_now
from core.database import Database
from core.importer import exchange_text, parse_json, publish_file, read_exchange, unpack
from core.models import DataError


def training(**extra):
    return {"type": "training", "date": "2030-01-09", "name": "仰卧起坐", "category": "strength", **extra}


def training_rest(**extra):
    return training(name="休息", category="rest", **extra)


def meal(**extra):
    return {"type": "meal", "date": "2030-01-08", "meal_type": "lunch",
            "foods": [{"name": "苹果", "portion": "一个"}], **extra}


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.db = Database(self.path / "test.sqlite3")
        self.addCleanup(self.db.close)

    def test_doc_samples_match_the_runtime_schema(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        for filename in ("README.md", "CHATGPT_PROJECT_INSTRUCTIONS.md"):
            text = (ROOT / filename).read_text(encoding="utf-8")
            sample = text.split("```json\n", 1)[1].split("```", 1)[0]
            validator.validate(parse_json(sample))
            self.db.import_records(unpack(parse_json(sample)))

    def test_batch_rollback_when_later_record_invalid(self):
        with self.assertRaisesRegex(DataError, "第 2 条.*date"):
            self.db.import_records([meal(), training(date="2030-02-30")])
        self.assertEqual(self.db.records(), [])

    def test_duplicate_import_with_reordered_fields_and_numeric_equivalence(self):
        item = training(sets=4, weight_kg=8, muscles=["核心", "上臂"], time="09:00")
        same = item | {"weight_kg": 8.0, "muscles": ["上臂", "核心"], "duration_min": None, "time": "09:00:00"}
        self.assertEqual(self.db.import_records([item, same]), (1, 1))
        self.assertEqual(len(self.db.records("training")), 1)
        self.assertEqual(self.db.import_records([same | {"time": "15:30"}]), (1, 0))

    def test_id_conflict_requires_edit(self):
        item = training(id="fake-test-id", sets=4)
        self.db.import_records([item])
        with self.assertRaisesRegex(DataError, "已存在"):
            self.db.import_records([item | {"sets": 5}])
        result = self.db.edit(item["id"], {"sets": 5})
        self.assertEqual(result["sets"], 5)
        self.assertEqual(self.db.import_records([item | {"sets": 5}]), (0, 1))

    def test_missing_day_and_time(self):
        item = meal(id="fake-day")
        del item["date"]
        today = local_now().date().isoformat()
        self.db.import_records([item])
        stored = self.db.get("fake-day")
        self.assertEqual(stored["date"], today)
        self.assertNotIn("time", stored)

    def test_rest_is_distinct_and_exclusive(self):
        self.db.import_records([training_rest(id="fake-rest")])
        with self.assertRaisesRegex(DataError, "互斥"):
            self.db.import_records([training()])
        self.db.delete("fake-rest")
        self.db.import_records([training(), training(name="游泳", category="cardio")])
        with self.assertRaisesRegex(DataError, "互斥"):
            self.db.import_records([training_rest()])
        self.assertEqual(len(self.db.records("training")), 2)

    def test_payload_errors(self):
        invalid = (
            meal(kcal_min=300, kcal_max=200),
            meal(kcal=250, kcal_min=300),
            meal(foods=[{"name": "示例菜", "kcal": 100, "kcal_max": 10}]),
            meal(foods=[]), meal(foods=[{"name": "[green]"}], kcal=float("inf")),
            meal(foods=[{"name": "示例菜", "portion": 15}]),
            training_rest(kcal=0),
        )
        for bad in invalid:
            with self.subTest(bad=bad), self.assertRaises(DataError):
                self.db.import_records([bad])
        self.assertEqual(self.db.records(), [])

    def test_edit_clear_field_and_invalid_change_rollback(self):
        self.db.import_records([meal(id="fake-meal", notes="暂记", kcal=300)])
        edited = self.db.edit("fake-meal", {"notes": None, "kcal": 350})
        self.assertNotIn("notes", edited)
        with self.assertRaises(DataError):
            self.db.edit("fake-meal", {"kcal": -30})
        with self.assertRaises(DataError):
            self.db.edit("fake-meal", {"date": None})
        self.assertEqual(self.db.get("fake-meal"), edited)
        self.db.delete("fake-meal")
        self.assertEqual(self.db.records("meal"), [])

    def test_explicit_food_and_profile_are_unique(self):
        profile = {"type": "profile", "established_on": "2030-01-01"}
        food = {"type": "food", "name": "ＴＥＳＴ tofu", "availability": "常见"}
        self.db.import_records([food, profile])
        for changed in (food | {"name": "test tofu"}, profile | {"height_cm": 182}):
            with self.assertRaisesRegex(DataError, "已有同一"):
                self.db.import_records([changed])

    def test_export_round_trip_and_sqlite_backup(self):
        self.db.import_records([meal(), training(), {
            "type": "profile", "id": "fake-profile", "established_on": "2030-01-01",
        }])
        records = self.db.records()
        for suffix in (".json", ".csv"):
            output = self.path / ("导出" + suffix)
            publish_file(output, lambda target: target.write_text(
                exchange_text(records, suffix), encoding="utf-8", newline=""
            ))
            self.assertEqual(read_exchange(output), records)
            with self.assertRaises(OSError):
                publish_file(output, lambda target: target.write_text("must not overwrite"))
            self.assertEqual(read_exchange(output), records)
        backup = self.path / "backup.sqlite3"
        publish_file(backup, self.db.backup)
        with closing(sqlite3.connect(backup)) as restored:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(restored.execute("SELECT count(*) FROM records").fetchone()[0], 3)

    def test_parser_rejects_duplicate_keys_and_wrong_version(self):
        with self.assertRaisesRegex(DataError, "重复"):
            parse_json('{"type":"meal","type":"training"}')
        with self.assertRaisesRegex(DataError, "schema_version"):
            unpack(parse_json('{"schema_version":true,"records":[]}'))
        with self.assertRaises(DataError):
            parse_json('{"n": NaN}')
        self.assertEqual(unpack(parse_json('```json\n{"type":"food","name":"豆奶"}\n```'))[0]["name"], "豆奶")
