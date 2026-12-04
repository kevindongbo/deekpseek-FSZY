"""Regenerate tests/fixtures/sample.xlsx — a synthetic Feishu-style monthly summary.

The layout mirrors the export shape the plugin must read: a group header row, a
column header row with summary columns and dated punch/result blocks, then one
row per person. Values are invented; no real employee data is stored here.
"""
from pathlib import Path

from openpyxl import Workbook

DATES = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"]
WEEKDAYS = ["星期日", "星期一", "星期二", "星期三"]
SUMMARY = [
    "应出勤时长(小时)",
    "工作日出勤天数",
    "休息日出勤天数",
    "实际出勤时长(小时)",
    "班内工作时长(小时)",
    "外出时长",
    "补卡次数",
]
ROWS = [
    [
        "甲", "43.8", "3.5", "0", "10.8", "10.8", "0", "0",
        "15:55,22:16", "09:36,18:13", "15:18", "15:08",
        "正常(15:55),正常(22:16)", "正常(09:36),正常(18:13)",
        "正常(15:18),缺卡(-)", "正常(15:08),尚未打卡(-)",
    ],
    [
        "乙", "43.8", "4", "0", "10.0", "10.0", "0", "0",
        "09:58", "09:58,16:17", "12:11,18:35", "12:23,15:43",
        "缺卡(-),正常(09:58)", "正常(09:58),正常(16:17)",
        "正常(12:11),正常(18:35)", "正常(12:23),正常(15:43)",
    ],
    [
        "丙", "43.8", "2", "0", "2.3", "2.3", "0", "0",
        "-", "-", "-", "20:44",
        "缺卡(-),请假(-);事假(下午)", "缺卡(-),缺卡(-)", "缺卡(-),缺卡(-)",
        "正常(20:44),尚未打卡(-)",
    ],
]


def main() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"

    sheet["A1"] = "姓名"
    sheet["B1"] = "出勤统计"
    sheet["I1"] = "打卡时间"
    sheet["M1"] = "每日考勤结果"
    sheet.merge_cells("B1:H1")
    sheet.merge_cells("I1:L1")
    sheet.merge_cells("M1:P1")

    for offset, label in enumerate(SUMMARY):
        sheet.cell(row=2, column=2 + offset, value=label)
    for offset, date in enumerate(DATES):
        sheet.cell(row=2, column=9 + offset, value=date)
    for offset, weekday in enumerate(WEEKDAYS):
        sheet.cell(row=2, column=13 + offset, value=f"{DATES[offset]} {weekday}")

    for row_index, row in enumerate(ROWS, start=3):
        for column_index, value in enumerate(row, start=1):
            sheet.cell(row=row_index, column=column_index, value=value)

    target = Path(__file__).with_name("fixtures") / "sample.xlsx"
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
