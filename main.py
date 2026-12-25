import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from rich.console import Console

from core.config import DATA
from core.database import Database
from core.models import DataError
from ui.tables import plain
from ui.terminal import Terminal


def main():
    parser = argparse.ArgumentParser(description="FitnessLab 本地运动与营养日志")
    parser.add_argument("--db", type=Path, default=DATA / "fitness.db", help="选择 SQLite 文件")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="省略则进入交互终端")
    options = parser.parse_args()
    console = Console()
    try:
        with closing(Database(options.db)) as database:
            terminal = Terminal(database, console)
            if options.command:
                return terminal.run_once(options.command)
            terminal.repl()
    except (DataError, OSError, sqlite3.Error) as exc:
        plain(console, f"无法打开 FitnessLab。{exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
