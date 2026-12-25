# Fitness Log

想看一眼这个月哪天练了，哪天明确休息？打开终端，用 Python 3.11 或更新版本导入两条虚构记录。

```sh
python -m pip install -r requirements.txt
python main.py --db demo.db import demo.json
python main.py --db demo.db training 2030-01
```

**1 月 8 日练深蹲，9 日休息，其他日期留空。** 我把主动休息和忘记记录分开统计，这样没写日志的一天也不会被算作休息。

我用 SQLite 保存记录，另做了饮食、测量趋势和 JSON 交换。用 `python main.py --db demo.db help` 查看命令。数据库、导出文件和图表只留在本机。

<details><summary>一条训练记录怎么写</summary>

```json
{"type": "training", "date": "2030-01-08", "category": "strength", "name": "深蹲"}
```

完整字段见 [交换格式](schemas/exchange.schema.json)。可运行 `python -m unittest discover` 检查导入、统计和终端显示。

</details>

演示数据和说明由 AI 协助整理。
