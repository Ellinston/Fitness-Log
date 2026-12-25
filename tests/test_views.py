import json
import os
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from core.config import ROOT
from modules.food_library import library
from modules.nutrition import aggregate, energy_range
from modules.report import summarize
from modules.training import streaks, summary, training_days
from modules.weight import daily_weights, trend_data, window_average
from tests.test_records import meal, training, training_rest


def weight(day, value, origin="measured"):
    return {"type": "weight", "date": day, "metrics": {"weight_kg": {"value": value, "origin": origin}}}


class StatisticsTests(unittest.TestCase):
    def test_seven_day_mean_uses_distinct_weighing_days(self):
        weights = [weight("2030-01-02", 71), weight("2030-01-02", 73), weight("2030-01-05", 75),
                   weight("2030-01-06", 70, "software_reference"), weight("2030-01-08", 78)]
        daily = daily_weights(weights)
        self.assertEqual(daily[date(2030, 1, 2)], 72)
        self.assertEqual(window_average(daily, date(2030, 1, 7)), (None, 2))
        self.assertEqual(window_average(daily, date(2030, 1, 8)), (75, 3))
        self.assertEqual(list(trend_data(weights)[1]), [date(2030, 1, 8)])

    def test_training_summary_mixed_days_and_streaks(self):
        records = [
            training(muscles=["核心"]), training(name="骑车", category="cardio"),
            training(name="平板支撑", muscles=["核心"]), training(name="伸展", date="2030-01-10", category="mixed"),
            training_rest(date="2030-01-12"), training_rest(date="2030-01-13"),
        ]
        self.assertEqual(training_days(records)[date(2030, 1, 9)], "mixed")
        self.assertEqual(summary(records)["days"], 2)
        self.assertEqual(summary(records)["sessions"], 4)
        self.assertEqual(summary(records)["muscles"], {"核心": 1})
        self.assertEqual(streaks(records, date(2030, 1, 13)), ("rest", 2, {"rest": 2, "training": 2}))
        self.assertEqual(streaks(records, date(2030, 1, 14))[:2], ("missing", 0))

    def test_meal_totals_track_missing_and_zero_separately(self):
        first = meal(foods=[{"name": "酸奶", "protein_g": 7, "kcal_min": 90, "kcal_max": 130},
                            {"name": "无糖茶", "protein_g": 0, "kcal_min": 0, "kcal_max": 0}])
        second = meal(foods=[{"name": "吐司", "protein_g": 4}, {"name": "肉片"}], kcal=300)
        totals = aggregate([first, second])
        self.assertEqual(totals["protein_g"], (7, 1))
        self.assertEqual(totals["kcal"], (300, 1))
        self.assertEqual(totals["vegetables_g"], (None, 0))
        self.assertEqual(energy_range(first), (90, 130))
        self.assertEqual(energy_range(first | {"kcal": 450}), (None, None))

    def test_food_counts_follow_deleted_or_edited_meals(self):
        recent = meal(date="2030-01-10", foods=[{"name": "ＴＯＦＵ", "portion": "两勺", "kcal": 120},
                                               {"name": "tofu"}, {"name": "蔬菜"}])
        previous = meal(foods=[{"name": "tofu", "portion": "一勺"}])
        manual = {"id": "fake-food", "name": "Tofu", "preference": "喜欢"}
        data = library([recent, previous], [manual], "tofu")[0]
        self.assertEqual((data["count"], data["last_date"], data["portion"]), (2, "2030-01-10", "两勺"))
        self.assertEqual(data["pairings"], ["蔬菜"])
        self.assertEqual(data["kcal"], 120)
        self.assertEqual(data["id"], "fake-food")
        self.assertEqual(library([previous], [manual], "tofu")[0]["count"], 1)

    def test_report_compares_two_non_overlapping_windows(self):
        records = [weight(f"2030-01-{day:02}", 76) for day in (1, 2, 3)]
        records += [weight(f"2030-01-{day:02}", 74) for day in (8, 9, 10)]
        stats = summarize(records, [], [], date(2030, 1, 8), date(2030, 1, 14))
        self.assertEqual(stats["weight_change"], -2)
        self.assertEqual(stats["weighing_days"], 3)
        self.assertEqual(stats["unlogged_training_days"], 7)


class TerminalTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.db_path = self.path / "isolated.sqlite3"

    def cli(self, *args, input=None, expected=0):
        process = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "main.py"), "--db", str(self.db_path), *args],
            cwd=ROOT, input=input, capture_output=True, encoding="utf-8",
            env={**os.environ, "MPLCONFIGDIR": str(self.path / "mpl")}, timeout=30,
        )
        self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
        return process.stdout

    def test_interactive_paste_month_chart_export_and_privacy(self):
        body = weight("2030-01-08", 74.1)
        body["metrics"]["bmi"] = {"value": 23.2, "origin": "reported"}
        data = [body, training(id="fake-workout"), training_rest(date="2030-01-11"), meal(), {
            "type": "profile", "id": "fake-profile", "established_on": "2030-01-01",
            "height_cm": 179, "goals": ["改善恢复"],
        }]
        self.assertIn("新增 5 条", self.cli(input=f"import\n{json.dumps(data, ensure_ascii=False)}\n.\nexit\n"))
        self.assertIn("改善恢复", self.cli("health"))
        calendar = self.cli("calendar", "2030-01")
        self.assertIn("09 S", calendar)
        self.assertIn("11 R", calendar)
        self.assertIn("苹果", self.cli("today", "2030-01-08"))
        self.assertIn("苹果", self.cli("food", "苹果"))
        self.assertIn("--yes", self.cli("delete", "fake-workout", expected=1))

        chart = self.path / "chart.png"
        self.cli("weight", str(chart))
        self.assertTrue(chart.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(chart.stat().st_size, 5000)

        export = self.path / "data.json"
        self.cli("export", str(export))
        self.assertNotIn("profile", {entry["type"] for entry in json.loads(export.read_text(encoding="utf-8"))["records"]})
        self.assertIn("已有同一", self.cli("import", "-", input='{"type":"profile","established_on":"2030-01-02"}',
                                           expected=1))
        self.assertIn("已修改", self.cli("edit", "fake-workout", "-", input='{"duration_min": 30}'))
        self.assertIn("30", self.cli("show", "fake-workout"))
        self.assertIn("已删除", self.cli("delete", "fake-workout", "--yes"))
