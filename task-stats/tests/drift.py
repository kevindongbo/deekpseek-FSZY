"""Explain the difference between the Lead's baseline snapshot and the live ledger.

The Bitable is a live sync target (a bot keeps writing/updating records), so the
baseline numbers from the task description (77 records) can drift. This script:
  1) recomputes the baseline from the saved 77-record snapshot (tests/_records.json)
     and compares it with the Lead's numbers -> proves the baseline was correct;
  2) re-reads the ledger now, recomputes the same way, fetches the plugin API and
     compares API vs live recompute -> proves the plugin is consistent with live data;
  3) diffs the two snapshots by 任务 ID and lists added/changed records so the drift
     is explainable.

Usage: .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\drift.py
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

BOT = Path(r"D:\deepseek工作\feishu-deepseek-bot")
TESTS = Path(r"D:\deepseek工作\task-stats\tests")
BASE = "http://127.0.0.1:61970/plugins/task-stats"
APP_TOKEN = os.environ.get("FEISHU_TASKSTATS_APP_TOKEN") or "FpPXbPlBMaEAFnsCgxecpwUNn1c"
TABLE_ID = os.environ.get("FEISHU_TASKSTATS_TABLE_ID") or "tblruosl6oChmwaP"
TZ = dt.timezone(dt.timedelta(hours=8))
DAY = 86400000

sys.path.insert(0, str(BOT))
os.chdir(BOT)
from config import load_config  # noqa: E402
from feishu_api import FeishuAPI  # noqa: E402

F_STATUS, F_KIND = "任务完成状态", "是否已逾期"
F_DUE, F_COMPLETED, F_CREATED = "截止时间", "完成时间", "创建时间"
F_ID, F_TITLE, F_OWNERS = "任务 ID", "任务标题", "负责人"

LEAD_BASELINE = {
    "all": {"total": 77, "done": 67, "todo": 10, "onTime": 33, "lateDone": 34, "overdueTodo": 7, "overdue": 41, "overdueRate": 53.2},
    "month": {"total": 9, "done": 1, "todo": 8, "onTime": 1, "lateDone": 0, "overdueTodo": 6, "overdue": 6, "overdueRate": 66.7},
}
report: dict = {"checks": []}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})


def ts(v) -> int:
    if isinstance(v, bool) or v is None:
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, list) and v:
        return ts(v[0])
    if isinstance(v, dict):
        return ts(v.get("value") or v.get("timestamp"))
    if isinstance(v, str) and v.strip().isdigit():
        return int(v)
    return 0


def text_of(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "".join(text_of(x) for x in v)
    if isinstance(v, dict):
        for k in ("text", "name", "value"):
            if isinstance(v.get(k), str):
                return v[k]
        return ""
    return ""


def done_of(v) -> bool:
    if isinstance(v, bool):
        return v
    return text_of(v).strip().lower() in ("true", "1")


def owners_of(v) -> list[dict]:
    out = []
    if isinstance(v, list):
        for item in v:
            if isinstance(item, dict):
                out.append({"id": str(item.get("id") or ""), "name": str(item.get("name") or item.get("en_name") or "")})
    return out


def normalize(raw: dict) -> dict:
    f = raw.get("fields") or {}
    done = done_of(f.get(F_STATUS))
    kind = text_of(f.get(F_KIND)).strip()
    return {
        "id": text_of(f.get(F_ID)) or raw.get("record_id", ""),
        "record_id": raw.get("record_id", ""),
        "title": text_of(f.get(F_TITLE)),
        "done": done,
        "due": ts(f.get(F_DUE)),
        "completed": ts(f.get(F_COMPLETED)),
        "created": ts(f.get(F_CREATED)),
        "kind": kind,
        "lateDone": kind == "完成但逾期",
        "overdueTodo": kind == "未完成且逾期",
        "overdue": kind in ("完成但逾期", "未完成且逾期"),
        "onTime": done and kind != "完成但逾期",
        "noDue": not ts(f.get(F_DUE)),
        "owners": owners_of(f.get(F_OWNERS)),
    }


def empty():
    return {"total": 0, "done": 0, "todo": 0, "onTime": 0, "lateDone": 0, "overdueTodo": 0, "overdue": 0, "noDue": 0}


def add(b, t):
    b["total"] += 1
    b["done" if t["done"] else "todo"] += 1
    if t["onTime"]:
        b["onTime"] += 1
    if t["lateDone"]:
        b["lateDone"] += 1
    if t["overdueTodo"]:
        b["overdueTodo"] += 1
    if t["overdue"]:
        b["overdue"] += 1
    if t["noDue"]:
        b["noDue"] += 1


def rates(b):
    out = dict(b)
    total = b["total"] or 0
    out["doneRate"] = round(b["done"] / total * 100, 1) if total else 0
    out["overdueRate"] = round(b["overdue"] / total * 100, 1) if total else 0
    out["onTimeRate"] = round(b["onTime"] / total * 100, 1) if total else 0
    return out


def bucket(tasks, frm=0, to=0):
    b = empty()
    for t in tasks:
        anchor = t["created"] or t["due"] or 0
        if (frm or to):
            if not anchor:
                continue
            if frm and anchor < frm:
                continue
            if to and anchor > to:
                continue
        add(b, t)
    return rates(b)


def compare(label, got, want):
    diffs = {}
    for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue"]:
        if got.get(k) != want[k]:
            diffs[k] = {"got": got.get(k), "want": want[k]}
    if abs((got.get("overdueRate") or 0) - want["overdueRate"]) > 0.11:
        diffs["overdueRate"] = {"got": got.get("overdueRate"), "want": want["overdueRate"]}
    check(label, not diffs, diffs)


def http_json(path):
    import urllib.request
    with urllib.request.urlopen(BASE + path, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def month_bounds():
    start = dt.datetime(2026, 11, 1, tzinfo=TZ)
    end = dt.datetime(2026, 12, 1, tzinfo=TZ) - dt.timedelta(milliseconds=1)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def diff_records(old, new):
    old_by_id = {t["id"]: t for t in old}
    new_by_id = {t["id"]: t for t in new}
    added = [new_by_id[i] for i in new_by_id if i not in old_by_id]
    removed = [old_by_id[i] for i in old_by_id if i not in new_by_id]
    changed = []
    for i in new_by_id:
        if i not in old_by_id:
            continue
        a, b = old_by_id[i], new_by_id[i]
        delta = {k: {"before": a.get(k), "after": b.get(k)} for k in ("done", "kind", "due", "completed", "created", "title", "owners")
                 if a.get(k) != b.get(k)}
        if delta:
            changed.append({"id": i, "title": b.get("title"), "delta": delta})
    return added, removed, changed


def main():
    snapshot = json.loads((TESTS / "_records.json").read_text(encoding="utf-8"))["records"]
    old = [normalize(r) for r in snapshot]
    report["snapshot"] = {"records": len(old), "all": bucket(old), "month": bucket(old, *month_bounds())}
    compare("baseline (all time) reproduced from 77-record snapshot", report["snapshot"]["all"], LEAD_BASELINE["all"])
    compare("baseline (2026-11) reproduced from 77-record snapshot", report["snapshot"]["month"], LEAD_BASELINE["month"])

    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    live_raw = api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=1000)
    live = [normalize(r) for r in live_raw]
    (TESTS / "_records-live.json").write_text(json.dumps({"records": live_raw}, ensure_ascii=False, indent=1), encoding="utf-8")
    report["live"] = {"records": len(live), "all": bucket(live), "month": bucket(live, *month_bounds())}

    added, removed, changed = diff_records(old, live)
    report["drift"] = {
        "added_count": len(added), "removed_count": len(removed), "changed_count": len(changed),
        "added": [{"id": t["id"], "title": t["title"], "done": t["done"], "kind": t["kind"],
                   "created": dt.datetime.fromtimestamp(t["created"] / 1000, TZ).strftime("%Y-%m-%d %H:%M") if t["created"] else "",
                   "due": dt.datetime.fromtimestamp(t["due"] / 1000, TZ).strftime("%Y-%m-%d %H:%M") if t["due"] else ""} for t in added],
        "changed": [{"id": c["id"], "title": c["title"], "delta": c["delta"]} for c in changed],
    }
    if len(live) != 77:
        print(f"NOTE: live ledger drifted from 77 to {len(live)} records; see _drift-report.json")

    # plugin API must equal the live recompute, whatever the live data is
    api_ov = http_json("/api/overview")
    api_month = http_json("/api/overview?from=2026-11-01&to=2026-11-30")
    report["api"] = {"all": api_ov.get("company"), "month": api_month.get("company"),
                     "source": api_ov.get("source")}
    compare("plugin API (all time) == live recompute", api_ov.get("company") or {}, report["live"]["all"])
    compare("plugin API (2026-11) == live recompute", api_month.get("company") or {}, report["live"]["month"])
    check("plugin source recordCount == live records", (api_ov.get("source") or {}).get("recordCount") == len(live),
          {"api": (api_ov.get("source") or {}).get("recordCount"), "live": len(live)})

    errors = [c for c in report["checks"] if not c["ok"]]
    report["summary"] = {"checks": len(report["checks"]), "failures": [c["name"] for c in errors]}
    (TESTS / "_drift-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"DRIFT checks={len(report['checks'])} failures={len(errors)}")
    for c in errors:
        print("FAIL:", c["name"])
    print("DRIFT-DATA:", json.dumps({"snapshot": report["snapshot"], "live": report["live"],
                                     "drift": {"added": report["drift"]["added_count"],
                                               "removed": report["drift"]["removed_count"],
                                               "changed": report["drift"]["changed_count"]}}, ensure_ascii=False))
    print("REPORT:", TESTS / "_drift-report.json")


if __name__ == "__main__":
    main()
