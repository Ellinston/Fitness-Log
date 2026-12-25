import argparse
import csv
import io
import json
import shlex
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from rich.console import Console

from core.config import ROOT, local_now
from core.importer import exchange_text, parse_json, publish_file, read_exchange, unpack
from core.models import DataError
from modules.food_library import library
from modules.health import record_measurement
from modules.nutrition import aggregate, by_date
from modules.report import summarize
from modules.training import month_bounds, summary
from ui.calendar import training_calendar
from ui.charts import draw_weight
from ui.tables import (
    display_number, food_table, health_table, meal_table, nutrition_summary,
    plain, report_summary, table, workout_summary, workout_table,
)


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        raise DataError(f"{message}\n{self.format_usage().strip()}")


class Terminal:
    def __init__(self, db, console):
        self.db = db
        self.console = console
        self.interactive = False
        self.commands = CommandParser(prog="FitnessLab", add_help=False)
        subcommands = self.commands.add_subparsers(dest="command", required=True)
        self.command_help = []

        def add(name, usage, description):
            command = subcommands.add_parser(name, help=description)
            self.command_help.append((f"{name} {usage}".strip(), description))
            return command

        add("health", "[天数]", "查看身体档案、训练目标与身体指标。").add_argument("days", type=days, nargs="?")
        add("weight", "[PNG 路径]", "生成体重和 BMI 趋势图。").add_argument("path", type=Path, nargs="?")
        measure = add("measure", "体重kg [BMI]", "按当前时间录入体重，可选填用户报告的 BMI。")
        measure.add_argument("kg", type=float)
        measure.add_argument("bmi", type=float, nargs="?")
        add("training", "[YYYY-MM]", "查看月历、训练明细和统计。").add_argument("month", nargs="?")
        add("calendar", "[YYYY-MM]", "查看月度打卡日历。").add_argument("month", nargs="?")
        add("diet", "[天数]", "查看近期餐食与估算。").add_argument("days", type=days, default=7, nargs="?")
        add("food", "[关键词]", "查看食物库。搜索时同时展示来源、喜好与搭配。").add_argument("keyword", nargs="?")
        add("today", "[YYYY-MM-DD]", "查看指定日期的饮食和运动。").add_argument("day", type=date.fromisoformat, nargs="?")
        add("week", "", "查看截至今天的最近七日汇总。")
        report = add("report", "[天数] [--save 文件]", "生成阶段综合统计，默认 28 天。")
        report.add_argument("days", type=days, default=28, nargs="?")
        report.add_argument("--save", type=Path)
        add("import", "[文件或 -]", "导入 JSON 或 FitnessLab CSV。交互模式可直接粘贴。").add_argument("path", nargs="?")
        export = add("export", "[文件] [--days 天数] [--profile]", "导出 JSON 或 CSV，可选包含身体档案。")
        export.add_argument("path", type=Path, nargs="?")
        export.add_argument("--days", type=days)
        export.add_argument("--profile", action="store_true")
        add("backup", "[SQLite 路径]", "生成含身体档案的完整 SQLite 备份。").add_argument("path", type=Path, nargs="?")
        add("show", "ID", "查看一条记录的完整 JSON。").add_argument("id")
        edit = add("edit", "ID [JSON 文件或 -]", "按字段修正记录。交互模式可直接粘贴。")
        edit.add_argument("id")
        edit.add_argument("path", nargs="?")
        delete = add("delete", "ID [--yes]", "删除一条记录。")
        delete.add_argument("id")
        delete.add_argument("--yes", action="store_true")
        add("help", "", "查看命令。")
        add("exit", "", "退出终端。")

    def run_once(self, arguments):
        try:
            options = vars(self.commands.parse_args(arguments))
            command = options.pop("command")
            if command != "exit":
                getattr(self, f"cmd_{command}")(**options)
        except (DataError, OSError, sqlite3.Error, UnicodeError, csv.Error) as exc:
            plain(self.console, f"操作失败。{exc}")
            return 1
        except (KeyboardInterrupt, EOFError):
            plain(self.console, "\n操作取消。")
            return 1
        except SystemExit as exc:
            return exc.code
        return 0

    def repl(self):
        self.interactive = True
        plain(self.console, "FitnessLab  输入 help 查看命令。")
        while True:
            try:
                line = input("FitnessLab > ").strip()
                tokens = shlex.split(line, posix=False)
                arguments = [token[1:-1] if token.startswith(('"', "'")) else token for token in tokens]
            except (KeyboardInterrupt, EOFError):
                plain(self.console, "")
                break
            except ValueError:
                plain(self.console, "参数引号未闭合。")
                continue
            if arguments == ["exit"]:
                break
            if arguments:
                self.run_once(arguments)

    def read_paste(self, path):
        if path and path != "-":
            return Path(path).read_text(encoding="utf-8-sig")
        if not self.interactive:
            if path == "-" or not sys.stdin.isatty():
                return sys.stdin.read()
            raise DataError("请提供文件路径，或使用 - 从标准输入读取 JSON。")
        plain(self.console, "粘贴 JSON 后，另起一行输入 . 并回车。")
        lines = []
        while (line := input()) != ".":
            lines.append(line)
        return "\n".join(lines)

    def cmd_help(self):
        table(self.console, "FitnessLab 命令", ("用法", "功能"), self.command_help)

    def cmd_health(self, days):
        end = local_now().date()
        start = period_start(end, days) if days else None
        health_table(self.console, self.db.records("profile"), self.db.records("weight", start, end if start else None))

    def cmd_weight(self, path):
        records = self.db.records("weight")
        if not any(record["metrics"].keys() & {"weight_kg", "bmi"} for record in records):
            plain(self.console, "暂无体重或 BMI 记录。")
            return
        path = path or timestamped("reports", "weight", ".png")
        if path.suffix.lower() != ".png":
            raise DataError("趋势图路径须以 .png 结尾。")
        publish_file(path, lambda target: draw_weight(records, target))
        plain(self.console, f"趋势图已保存至 {path.resolve()}")

    def cmd_measure(self, kg, bmi):
        added, _ = record_measurement(self.db, kg, bmi)
        plain(self.console, "体重已记录。使用 health 查看数据及来源。" if added else "这条体重记录已存在。")

    def month_view(self, month):
        today = local_now().date()
        start, end = month_bounds(month or today.strftime("%Y-%m"))
        records = self.db.records("training", start, end)
        training_calendar(self.console, start, records, today)
        return today, start, end, records

    def cmd_training(self, month):
        today, start, end, records = self.month_view(month)
        workout_table(self.console, records)
        workout_summary(self.console, summary(records), "本月" if start <= today <= end else "所选月")
        if start <= today <= end:
            monday = today - timedelta(days=today.weekday())
            workout_summary(self.console, summary(self.db.records("training", monday, today)), "本周（周一起）")

    def cmd_calendar(self, month):
        self.month_view(month)

    def cmd_diet(self, days):
        end = local_now().date()
        records = self.db.records("meal", period_start(end, days), end)
        meal_table(self.console, records)
        nutrition_summary(self.console, aggregate(records), len(records))

    def cmd_food(self, keyword):
        items = library(self.db.records("meal"), self.db.records("food"), keyword or "")
        food_table(self.console, items, detailed=bool(keyword))

    def cmd_today(self, day):
        day = day or local_now().date()
        plain(self.console, day)
        meals = self.db.records("meal", day, day)
        workout_table(self.console, self.db.records("training", day, day))
        meal_table(self.console, meals)
        nutrition_summary(self.console, aggregate(meals), len(meals))

    def period_report(self, days):
        end = local_now().date()
        start = period_start(end, days)
        meals = self.db.records("meal", start, end)
        stats = summarize(
            self.db.records("weight", min(start, period_start(end, 14)), end),
            self.db.records("training", start, end),
            meals, start, end,
        )
        return stats, start, end, meals

    def cmd_week(self):
        stats, start, end, meals = self.period_report(7)
        report_summary(self.console, stats, start, end)
        daily = by_date(meals)
        rows = []
        for offset in range(7):
            day = (start + timedelta(days=offset)).isoformat()
            day_meals = daily.get(day, [])
            known = aggregate(day_meals)
            rows.append((day, len(day_meals), display_number(known["kcal"][0]), display_number(known["protein_g"][0])))
        table(self.console, "逐日已知小计", ("日期", "记录餐次", "热量 kcal", "蛋白质 g"), rows)

    def cmd_report(self, days, save):
        stats, start, end, _ = self.period_report(days)
        report_summary(self.console, stats, start, end)
        if save:
            buffer = io.StringIO()
            report_summary(Console(file=buffer, width=100, color_system=None), stats, start, end)
            publish_file(save, lambda target: target.write_text(buffer.getvalue(), encoding="utf-8"))
            plain(self.console, f"报告已保存至 {save.resolve()}")

    def cmd_import(self, path):
        records = read_exchange(Path(path)) if path and path != "-" else unpack(parse_json(self.read_paste(path)))
        added, duplicates = self.db.import_records(records)
        plain(self.console, f"导入完成。新增 {added} 条，跳过重复 {duplicates} 条。")

    def cmd_export(self, path, days, profile):
        path = path or timestamped("exports", "fitness", ".json")
        end = local_now().date()
        records = self.db.records(start=period_start(end, days), end=end, undated=True) if days else self.db.records()
        records = [record for record in records if record["type"] != "profile" or profile]
        content = exchange_text(records, path.suffix.lower())
        publish_file(path, lambda target: target.write_text(content, encoding="utf-8", newline=""))
        plain(self.console, f"已导出 {len(records)} 条记录至 {path.resolve()}")

    def cmd_backup(self, path):
        if path and path.suffix.lower() not in {".sqlite3", ".sqlite", ".db"}:
            raise DataError("备份路径须使用 .sqlite3、.sqlite 或 .db。")
        path = path or timestamped("backups", "fitness", ".sqlite3")
        publish_file(path, self.db.backup)
        plain(self.console, f"已生成完整 SQLite 备份 {path.resolve()}")

    def cmd_show(self, id):
        self.console.print(
            json.dumps(self.db.get(id), ensure_ascii=False, indent=2), markup=False, highlight=False, soft_wrap=True
        )

    def cmd_edit(self, id, path):
        self.db.get(id)
        self.db.edit(id, parse_json(self.read_paste(path)))
        plain(self.console, f"已修改 {id}。")

    def cmd_delete(self, id, yes):
        if not yes:
            record = self.db.get(id)
            if not self.interactive:
                raise DataError("请核对记录后使用 --yes 确认删除。")
            label = " ".join(str(record[key]) for key in ("type", "date", "time", "name") if key in record)
            if input(f"删除 {id}（{label}）？输入 yes 确认。 ").strip() != "yes":
                plain(self.console, "已取消删除。")
                return
        self.db.delete(id)
        plain(self.console, f"已删除 {id}。")


def days(value):
    count = int(value)
    if not 1 <= count <= 3660:
        raise argparse.ArgumentTypeError("天数须在 1 至 3660 之间。")
    return count


def period_start(end, count):
    return end - timedelta(days=count - 1)


def timestamped(folder, name, suffix):
    return ROOT / folder / f"{name}-{local_now():%Y%m%d-%H%M%S-%f}{suffix}"
