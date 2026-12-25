from calendar import Calendar

from rich.table import Table
from rich.text import Text

from modules.training import LABELS, SYMBOLS, training_days


def training_calendar(console, start, records, today):
    states = training_days(records)
    table = Table(title=f"{start:%Y-%m} 运动日历", expand=True, show_lines=True)
    for weekday in ("一", "二", "三", "四", "五", "六", "日"):
        table.add_column(weekday, justify="center", min_width=4)
    for week in Calendar().monthdayscalendar(start.year, start.month):
        cells = []
        for number in week:
            if number == 0:
                cells.append("")
                continue
            day = start.replace(day=number)
            status = states.get(day)
            if status is None and day > today:
                cells.append(Text(f"{day.day:02}", style="dim"))
            else:
                symbol, style = SYMBOLS[status or "missing"]
                cells.append(Text(f"{day.day:02} {symbol}", style=style))
        table.add_row(*cells)
    console.print(table)
    legend = Text()
    for category, (symbol, style) in SYMBOLS.items():
        legend.append(f"{symbol} {LABELS[category]}   ", style=style)
    console.print(legend)
