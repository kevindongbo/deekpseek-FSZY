#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Independent ground-truth aggregation for the 飞书任务统计 (task-stats) plugin.

用途：不经过插件、不经过 DSH，直接从飞书多维表格「任务明细」把口径重算一遍，
      用它的数字给后端返回的 company / people / daily / groupsSummary / overdueMissing 做校验。

只读：本脚本只调用 Bitable 的 list records 接口（GET），不写多维表格、不改任何插件文件。

运行（工作目录 = 机器人项目，因为 config.load_dotenv() 读 cwd/.env）：
    cd D:\\deepseek工作\\feishu-deepseek-bot
    .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\truth_agg.py

    # 换窗口 / 落盘 / 固定 now（便于重复运行得到完全一致的输出）
    .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\truth_agg.py \\
        --from 2026-11-01 --to 2026-11-17 \\
        --out D:\\deepseek工作\\task-stats\\tests\\_truth-report.json \\
        --now "2026-11-17 23:20:11"

    # 日期也接受 epoch 毫秒
    ... --now 1794931211123

    # 相对路径的 --out 按「启动时的 cwd」解析，不会被脚本内部的 chdir 带偏
    ... --out tests\\_truth-report.json

口径（与插件 index.js 对齐，全部按北京时间 +08:00 计算）：

  窗口      任务「创建时间」落在 [from 当天 00:00:00.000, to 当天 23:59:59.999]，含首尾。
  全天任务  「截止时间 % 86400000 == 0」即飞书把全天任务的截止存成 UTC 零点；
            这类任务的截止时刻 = 该 UTC 日期在本地（北京）的 23:59:59.999。
            其余任务截止时刻 = 原时间戳。没有截止时间 → 截止时刻 0，永不逾期。
  任务级    lateDone    = 已完成 且 完成时间 > 截止时刻
            overdueTodo = 未完成 且 now > 截止时刻
            overdue     = lateDone or overdueTodo
            onTime      = 已完成 且 !lateDone（含无截止时间的已完成任务，与后端一致）
  个人级    selfDone    = 任务已完成 或 本人出现在「任务已完成人员」
            ownDone     = selfDone
            ownLate     = 任务逾期 且 selfDone            —— 只展示，不计入个人逾期
            ownOverdue  = !selfDone 且 任务逾期            —— 个人逾期率的分子
            个人逾期率  = ownOverdue / 该人任务数
  按天      窗口最后 7 个自然日（按截止时刻的本地日期归日，取窗口内任务）：
            due=当日到期数, onTime/late/open 互斥, settled=onTime+late+open,
            onTimeRate=onTime/settled（settled 可能 < due：当天还没到期/未完成的任务不算进分母，
            与后端 daily.onTimeRate 完全一致）。
  分组      按「自定义分组」拆；空值归「未填」；四类固定都输出（无数据则为 0）。
  逾期未完成 逾期任务里「负责人 − 任务已完成人员」非空的：完成 finishedCount/ownerCount，
            未完成人名 missing；再按人计数。

百分比一律输出 0-100 的一位小数，取整方式照抄后端 Math.round(x * 1000) / 10
（即 floor(x*1000+0.5)/10，python round() 的银行家舍入不能用）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
from pathlib import Path

BOT = Path(r"D:\deepseek工作\feishu-deepseek-bot")
APP_TOKEN = os.environ.get("FEISHU_TASKSTATS_APP_TOKEN") or "FpPXbPlBMaEAFnsCgxecpwUNn1c"
TABLE_ID = os.environ.get("FEISHU_TASKSTATS_TABLE_ID") or "tblruosl6oChmwaP"

DEFAULT_FROM = "2026-11-01"
DEFAULT_TO = "2026-11-17"

DAY_MS = 86_400_000
DAILY_DAYS = 7
MAX_RECORDS = 5000

TZ = dt.timezone(dt.timedelta(hours=8))  # Asia/Shanghai，无夏令时
TZ_LABEL = "Asia/Shanghai (+08:00)"

# 字段名（表头就是中文，直接按名字取）
F_ID = "任务 ID"
F_TITLE = "任务标题"
F_STATUS = "任务完成状态"
F_DUE = "截止时间"
F_COMPLETED = "完成时间"
F_CREATED = "创建时间"
F_OWNERS = "负责人"
F_FINISHERS = "任务已完成人员"
F_MODE = "任务完成方式"
F_GROUP = "自定义分组"

GROUPS = ["公司任务", "部门任务", "单个成员任务", "未填"]
UNASSIGNED = "未指派"


# --------------------------------------------------------------------- 取值
def to_ms(value) -> int:
    """Bitable 日期字段 -> 毫秒；容忍 int/float/str/list/dict/None（s 与 ms 都吃）。"""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        n = float(value)
        if n <= 0:
            return 0
        # 秒级时间戳（< 1e11）换算成毫秒
        return int(n) if n >= 1e11 else int(n * 1000)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return 0
        if s.isdigit():
            return to_ms(int(s))
        try:
            parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if parsed.tzinfo is None:  # 只给日期/无时区时按北京时间解释
                parsed = parsed.replace(tzinfo=TZ)
            return int(parsed.timestamp() * 1000)
        except ValueError:
            return 0
    if isinstance(value, list):
        return to_ms(value[0]) if value else 0
    if isinstance(value, dict):
        for key in ("value", "timestamp", "text"):
            if key in value:
                return to_ms(value[key])
    return 0


def text_of(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "".join(text_of(item) for item in value)
    if isinstance(value, dict):
        for key in ("text", "name", "value", "link"):
            if isinstance(value.get(key), str):
                return value[key]
        return ""
    return ""


def done_of(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return text_of(value).strip().lower() in ("true", "1", "是", "已完成", "checked")


def people_of(value) -> list[dict]:
    """人员字段 -> [{'id','name'}]，按 id（无 id 时按名字）去重，保持原顺序。"""
    if not isinstance(value, list):
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, dict):
            pid = str(item.get("id") or item.get("open_id") or "")
            name = str(item.get("name") or item.get("en_name") or pid or "").strip()
        else:
            pid, name = "", text_of(item).strip()
        if not name:
            continue
        key = pid or name
        if key in seen:
            continue
        seen.add(key)
        out.append({"id": pid, "name": name})
    return out


def local(ms: int) -> dt.datetime | None:
    return dt.datetime.fromtimestamp(ms / 1000, tz=TZ) if ms else None


def fmt_dt(ms: int) -> str:
    d = local(ms)
    return d.strftime("%Y-%m-%d %H:%M") if d else ""


def fmt_dt_sec(ms: int) -> str:
    d = local(ms)
    return d.strftime("%Y-%m-%d %H:%M:%S") if d else ""


def day_key(ms: int) -> str:
    d = local(ms)
    return d.strftime("%Y-%m-%d") if d else ""


# ------------------------------------------------------------------- 时间口径
def is_all_day(due: int) -> bool:
    """飞书把全天任务的截止时间存成 UTC 零点，所以整 UTC 零点即全天任务。"""
    return due > 0 and due % DAY_MS == 0


def deadline_of(due: int) -> int:
    """全天任务 -> 该 UTC 日期在本地（北京）的 23:59:59.999；其余 -> 原值。"""
    if due <= 0:
        return 0
    if not is_all_day(due):
        return due
    utc = dt.datetime.fromtimestamp(due / 1000, tz=dt.timezone.utc)
    midnight = dt.datetime(utc.year, utc.month, utc.day, tzinfo=TZ)
    return int(midnight.timestamp() * 1000) + DAY_MS - 1


def parse_day(text: str) -> dt.date:
    try:
        return dt.datetime.strptime(text.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        raise SystemExit(f"日期解析失败：{text!r}（要 YYYY-MM-DD）") from None


def day_start_ms(d: dt.date) -> int:
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp() * 1000)


def day_end_ms(d: dt.date) -> int:
    return day_start_ms(d) + DAY_MS - 1


def parse_now(text: str | None) -> int:
    if not text:
        return int(dt.datetime.now(tz=TZ).timestamp() * 1000)
    s = str(text).strip()
    if s.isdigit():
        return to_ms(int(s))
    s = s.replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return int(dt.datetime.strptime(s, fmt).replace(tzinfo=TZ).timestamp() * 1000)
        except ValueError:
            continue
    raise SystemExit(f"--now 解析失败：{text!r}（要 'YYYY-MM-DD HH:MM:SS' 或 epoch 毫秒）")


# --------------------------------------------------------------------- 归一
def normalize(record: dict) -> dict:
    f = record.get("fields") or {}
    done = done_of(f.get(F_STATUS))
    due = to_ms(f.get(F_DUE))
    completed = to_ms(f.get(F_COMPLETED))
    created = to_ms(f.get(F_CREATED))
    owners = people_of(f.get(F_OWNERS))
    finishers = people_of(f.get(F_FINISHERS))
    deadline = deadline_of(due)
    late_done = bool(done and deadline > 0 and completed > 0 and completed > deadline)
    has_deadline = deadline > 0
    return {
        "record_id": record.get("record_id") or "",
        "id": text_of(f.get(F_ID)) or record.get("record_id") or "",
        "title": text_of(f.get(F_TITLE)).strip() or "(无标题)",
        "done": done,
        "due": due,
        "all_day": is_all_day(due),
        "deadline": deadline,
        "completed": completed,
        "created": created,
        "late_done": late_done,
        # overdueTodo 还要看 now，finalize_task 里统一判定
        "overdue_possible": bool((not done) and has_deadline),
        "mode": text_of(f.get(F_MODE)).strip(),
        "group": text_of(f.get(F_GROUP)).strip(),
        "owners": owners,
        "finishers": finishers,
        "owner_count": len(owners),
        "finisher_count": len(finishers),
    }


def finalize_task(task: dict, now_ms: int) -> dict:
    task["overdue_todo"] = bool(task["overdue_possible"] and now_ms > task["deadline"])
    task["overdue"] = bool(task["late_done"] or task["overdue_todo"])
    task["on_time"] = bool(task["done"] and not task["late_done"])
    task["no_due"] = task["due"] == 0
    task["self_done_by"] = {p["id"] or p["name"] for p in task["finishers"]}
    return task


def self_done(task: dict, person_key: str) -> bool:
    return bool(task["done"] or person_key in task["self_done_by"])


# --------------------------------------------------------------------- 比率
def pct(numerator: int, denominator: int) -> float:
    """后端写法 Math.round(x * 1000) / 10；python 的 round() 是银行家舍入，不能用。"""
    if not denominator:
        return 0.0
    return math.floor((numerator / denominator) * 1000 + 0.5) / 10.0


def empty_bucket() -> dict:
    return {"total": 0, "done": 0, "todo": 0, "onTime": 0, "lateDone": 0,
            "overdueTodo": 0, "overdue": 0, "noDue": 0}


def add_to_bucket(bucket: dict, task: dict) -> None:
    bucket["total"] += 1
    bucket["done" if task["done"] else "todo"] += 1
    bucket["onTime"] += 1 if task["on_time"] else 0
    bucket["lateDone"] += 1 if task["late_done"] else 0
    bucket["overdueTodo"] += 1 if task["overdue_todo"] else 0
    bucket["overdue"] += 1 if task["overdue"] else 0
    bucket["noDue"] += 1 if task["no_due"] else 0


# --------------------------------------------------------------------- 聚合
def aggregate(tasks: list[dict], from_day: dt.date, to_day: dt.date) -> dict:
    company = empty_bucket()
    buckets: dict[str, dict] = {}
    names: dict[str, str] = {}
    ids: dict[str, str] = {}

    for task in tasks:
        add_to_bucket(company, task)
        owners = task["owners"] or [{"id": "", "name": UNASSIGNED, "pseudo": True}]
        for owner in owners:
            key = owner["id"] or owner["name"] or "unassigned"
            row = buckets.get(key)
            if row is None:
                row = buckets[key] = {**empty_bucket(), "ownDone": 0, "ownLate": 0, "ownOverdue": 0}
                names[key] = owner["name"] or UNASSIGNED
                ids[key] = owner["id"]
            if owner["name"]:
                names[key] = owner["name"]
            add_to_bucket(row, task)
            mine_done = self_done(task, key)
            if mine_done:
                row["ownDone"] += 1
                if task["overdue"]:
                    # 口径：任务逾期且本人已完成 —— 只展示，不计个人逾期
                    row["ownLate"] += 1
            elif task["overdue"]:
                row["ownOverdue"] += 1

    people = []
    for key, row in buckets.items():
        total = row["total"]
        people.append({
            "id": ids[key],
            "name": names[key],
            "total": total,
            "ownDone": row["ownDone"],
            "ownLate": row["ownLate"],
            "ownOverdue": row["ownOverdue"],
            "ownDoneRate": pct(row["ownDone"], total),
            "ownOverdueRate": pct(row["ownOverdue"], total),
        })
    people.sort(key=lambda p: (-p["total"], p["name"], p["id"]))

    # 最近 7 个自然日（按截止时刻的本地日期归日），只统计窗口内任务
    days = [to_day - dt.timedelta(days=offset) for offset in range(DAILY_DAYS - 1, -1, -1)]
    daily_map = {d.strftime("%Y-%m-%d"): {"date": d.strftime("%Y-%m-%d"),
                                          "label": d.strftime("%m-%d"),
                                          "due": 0, "onTime": 0, "late": 0, "open": 0} for d in days}
    for task in tasks:
        bucket = daily_map.get(day_key(task["deadline"]))
        if bucket is None:
            continue
        bucket["due"] += 1
        if task["late_done"]:
            bucket["late"] += 1
        elif task["on_time"]:
            bucket["onTime"] += 1
        elif task["overdue_todo"]:
            bucket["open"] += 1
    daily = []
    for d in days:
        bucket = daily_map[d.strftime("%Y-%m-%d")]
        settled = bucket["onTime"] + bucket["late"] + bucket["open"]
        daily.append({**bucket, "settled": settled,
                      "onTimeRate": pct(bucket["onTime"], settled)})

    groups: dict[str, dict] = {name: {**empty_bucket(), "group": name} for name in GROUPS}
    for task in tasks:
        key = task["group"] or "未填"
        row = groups.get(key)
        if row is None:
            row = groups[key] = {**empty_bucket(), "group": key}
        add_to_bucket(row, task)
    groups_summary = [{"group": row["group"], "total": row["total"],
                       "onTime": row["onTime"], "lateDone": row["lateDone"],
                       "overdueTodo": row["overdueTodo"],
                       "onTimeRate": pct(row["onTime"], row["total"])}
                      for row in groups.values()]
    groups_summary.sort(key=lambda g: (-g["total"], GROUPS.index(g["group"]) if g["group"] in GROUPS else 99, g["group"]))

    missing: list[dict] = []
    by_person: dict[str, dict] = {}
    for task in tasks:
        if not task["overdue"]:
            continue
        finished = {p["id"] or p["name"] for p in task["finishers"]}
        absent = [p for p in task["owners"] if (p["id"] or p["name"]) not in finished]
        if not absent:
            continue
        missing.append({
            "title": task["title"],
            "due": task["due"],
            "allDay": task["all_day"],
            "dueText": day_key(task["deadline"]) if task["all_day"] else fmt_dt(task["deadline"]),
            "deadline": task["deadline"],
            "deadlineText": fmt_dt_sec(task["deadline"]),
            "finishedCount": task["finisher_count"],
            "ownerCount": task["owner_count"],
            "finishedText": f'{task["finisher_count"]}/{task["owner_count"]}',
            "missing": [p["name"] for p in absent],
            "lateDone": task["late_done"],
            "overdueTodo": task["overdue_todo"],
        })
        for person in absent:
            key = person["id"] or person["name"]
            row = by_person.get(key) or {"id": person["id"], "name": person["name"], "count": 0}
            row["count"] += 1
            by_person[key] = row
    missing.sort(key=lambda m: (m["due"] or 0, m["title"]))
    missing_by_person = sorted(by_person.values(), key=lambda r: (-r["count"], r["name"]))

    total = company["total"]
    company_out = {
        "total": total,
        "done": company["done"],
        "todo": company["todo"],
        "onTime": company["onTime"],
        "lateDone": company["lateDone"],
        "overdueTodo": company["overdueTodo"],
        "overdue": company["overdue"],
        "noDue": company["noDue"],
        "doneRate": pct(company["done"], total),
        "onTimeRate": pct(company["onTime"], total),
        "overdueRate": pct(company["overdue"], total),
    }

    return {
        "company": company_out,
        "people": people,
        "daily": daily,
        "groupsSummary": groups_summary,
        "overdueMissing": {"tasks": missing, "byPerson": missing_by_person},
    }


# --------------------------------------------------------------------- 主流程
def load_records() -> list[dict]:
    if not BOT.is_dir():
        raise SystemExit(f"找不到机器人项目目录：{BOT}")
    sys.path.insert(0, str(BOT))
    os.chdir(BOT)  # config.load_dotenv() 读 cwd/.env
    from config import load_config  # noqa: E402
    from feishu_api import FeishuAPI  # noqa: E402

    cfg = load_config()
    if not cfg.app_id or not cfg.app_secret:
        raise SystemExit("缺少 FEISHU_APP_ID / FEISHU_APP_SECRET，检查 feishu-deepseek-bot/.env")
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    return api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=MAX_RECORDS)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="飞书任务统计的独立真值计算（只读）")
    parser.add_argument("--from", dest="from_day", default=DEFAULT_FROM, help="创建时间起始日 YYYY-MM-DD（含）")
    parser.add_argument("--to", dest="to_day", default=DEFAULT_TO, help="创建时间结束日 YYYY-MM-DD（含）")
    parser.add_argument("--now", dest="now", default=None,
                        help="用于判定未完成逾期的时点，默认当前时间；'YYYY-MM-DD HH:MM:SS' 或 epoch 毫秒")
    parser.add_argument("--out", dest="out", default=None, help="同时把 JSON 写到这个文件")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows 控制台默认 cp936，中文会炸
    except (AttributeError, OSError):
        pass

    # 相对 --out 按启动时的 cwd 解析：load_records() 会把进程 cwd 切到机器人项目
    out_path = None
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = Path.cwd() / out_path

    from_day = parse_day(args.from_day)
    to_day = parse_day(args.to_day)
    if to_day < from_day:
        raise SystemExit("--to 早于 --from")
    now_ms = parse_now(args.now)
    lo, hi = day_start_ms(from_day), day_end_ms(to_day)

    records = load_records()
    tasks = [finalize_task(normalize(r), now_ms) for r in records]
    scoped = [t for t in tasks if t["created"] and lo <= t["created"] <= hi]
    scoped.sort(key=lambda t: (t["created"], t["id"], t["record_id"]))

    result = {
        "meta": {
            "generatedAt": fmt_dt_sec(now_ms),
            "nowMs": now_ms,
            "window": {"from": from_day.strftime("%Y-%m-%d"), "to": to_day.strftime("%Y-%m-%d"),
                       "fromMs": lo, "toMs": hi},
            "dailyDays": DAILY_DAYS,
            "timezone": TZ_LABEL,
            "source": {"appToken": APP_TOKEN, "tableId": TABLE_ID,
                       "recordCount": len(records), "scopedCount": len(scoped)},
            "rateUnit": "percent, floor(x*1000+0.5)/10 (same as backend Math.round(x*1000)/10)",
            "allDayTasks": sum(1 for t in scoped if t["all_day"]),
            "notes": [
                "窗口按创建时间；逾期未完成按 now 与截止时刻比较，now 可用 --now 固定。",
                "全天任务 = 截止时间整 UTC 零点，截止时刻取该日期本地 23:59:59.999。",
                "onTime = 已完成且未逾期完成（无截止时间的已完成任务也算按时，与后端一致）。",
                "ownLate 只展示，不做个人逾期分子；个人逾期率 = ownOverdue/total。",
                "daily.onTimeRate = onTime/settled，settled=onTime+late+open，可能小于 due。",
                "分组空值记为「未填」，四类固定输出（后端标签是 (未填)）。",
            ],
        },
        **aggregate(scoped, from_day, to_day),
    }

    text = json.dumps(result, ensure_ascii=False, indent=2)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
