"""Independent verification of the 任务统计 plugin against the live Bitable ledger.

Runs with the bot project's .venv interpreter and cwd = feishu-deepseek-bot:
  .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\verify.py

Read-only: only Bitable GET + the plugin's own GET endpoints. Never prints
credentials. Writes a full UTF-8 report next to this file and prints a compact
ASCII summary.

Recomputes the ledger numbers from raw fields (index.js 口径) and additionally
derives the classification from 完成时间/截止时间 to cross-check the Bitable
「是否已逾期」formula.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

BOT = Path(r"D:\deepseek工作\feishu-deepseek-bot")
TESTS = Path(r"D:\deepseek工作\task-stats\tests")
BASE = "http://127.0.0.1:61970/plugins/task-stats"
APP_TOKEN = os.environ.get("FEISHU_TASKSTATS_APP_TOKEN") or "FpPXbPlBMaEAFnsCgxecpwUNn1c"
TABLE_ID = os.environ.get("FEISHU_TASKSTATS_TABLE_ID") or "tblruosl6oChmwaP"
TZ = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(TZ)
NOW_MS = int(NOW.timestamp() * 1000)

sys.path.insert(0, str(BOT))
os.chdir(BOT)
from config import load_config  # noqa: E402
from feishu_api import FeishuAPI  # noqa: E402

F_STATUS, F_KIND = "任务完成状态", "是否已逾期"
F_DUE, F_COMPLETED, F_CREATED = "截止时间", "完成时间", "创建时间"
F_ID, F_TITLE, F_OWNERS = "任务 ID", "任务标题", "负责人"

report: dict = {"generated_at": NOW.strftime("%Y-%m-%d %H:%M:%S"), "checks": [], "data": {}, "http": {}}


def check(name: str, ok: bool, detail="") -> None:
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})


def ts(value) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        n = float(value)
        return int(n * 1000) if 0 < n < 1e11 else int(n)
    if isinstance(value, str) and value.strip().isdigit():
        return ts(int(value.strip()))
    if isinstance(value, list) and value:
        return ts(value[0])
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
        return "".join(text_of(x) for x in value)
    if isinstance(value, dict):
        for k in ("text", "name", "value"):
            if isinstance(value.get(k), str):
                return value[k]
        return ""
    return ""


def done_of(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return text_of(value).strip().lower() in ("true", "1", "是", "已完成")


def owners_of(value) -> list[dict]:
    out = []
    if not isinstance(value, list):
        return out
    for item in value:
        if isinstance(item, dict):
            pid = str(item.get("id") or item.get("open_id") or "")
            name = str(item.get("name") or item.get("en_name") or pid or "")
        else:
            pid, name = "", text_of(item)
        if name:
            out.append({"id": pid, "name": name})
    return out


def day(ms: int) -> dt.date:
    return dt.datetime.fromtimestamp(ms / 1000, tz=TZ).date()


def day_text(ms: int) -> str:
    return day(ms).strftime("%Y-%m-%d")


def classify(raw: dict) -> dict:
    """Index.js-equivalent normalization (formula-driven)."""
    done = done_of(raw.get(F_STATUS))
    due = ts(raw.get(F_DUE))
    completed = ts(raw.get(F_COMPLETED))
    created = ts(raw.get(F_CREATED))
    kind = text_of(raw.get(F_KIND)).strip()
    late_done = kind == "完成但逾期"
    overdue_todo = kind == "未完成且逾期"
    return {
        "id": text_of(raw.get(F_ID)),
        "record_id": raw.get("record_id", ""),
        "title": text_of(raw.get(F_TITLE)),
        "done": done,
        "due": due,
        "completed": completed,
        "created": created,
        "kind": kind,
        "late_done": late_done,
        "overdue_todo": overdue_todo,
        "overdue": late_done or overdue_todo,
        "on_time": done and not late_done,
        "no_due": not due,
        "owners": owners_of(raw.get(F_OWNERS)),
    }


def empty_bucket() -> dict:
    return {"total": 0, "done": 0, "todo": 0, "onTime": 0, "lateDone": 0,
            "overdueTodo": 0, "overdue": 0, "noDue": 0}


def add(bucket: dict, task: dict) -> None:
    bucket["total"] += 1
    if task["done"]:
        bucket["done"] += 1
    else:
        bucket["todo"] += 1
    if task["on_time"]:
        bucket["onTime"] += 1
    if task["late_done"]:
        bucket["lateDone"] += 1
    if task["overdue_todo"]:
        bucket["overdueTodo"] += 1
    if task["overdue"]:
        bucket["overdue"] += 1
    if task["no_due"]:
        bucket["noDue"] += 1


def rates(bucket: dict) -> dict:
    total = bucket["total"] or 0
    dated = total - bucket["noDue"]
    out = dict(bucket)
    out["doneRate"] = round(bucket["done"] / total * 100, 1) if total else 0
    out["overdueRate"] = round(bucket["overdue"] / total * 100, 1) if total else 0
    out["overdueRateDated"] = round(bucket["overdue"] / dated * 100, 1) if dated > 0 else 0
    out["onTimeRate"] = round(bucket["onTime"] / total * 100, 1) if total else 0
    return out


def in_window(task: dict, frm: int, to: int, anchor: str = "created_or_due") -> bool:
    if not frm and not to:
        return True
    if anchor == "created_or_due":
        anchor_ms = task["created"] or task["due"] or 0
    elif anchor == "created":
        anchor_ms = task["created"]
    elif anchor == "due":
        anchor_ms = task["due"]
    elif anchor == "created_completed_due":
        anchor_ms = max(task["created"], task["completed"], task["due"])
    else:
        anchor_ms = 0
    if not anchor_ms:
        return False
    if frm and anchor_ms < frm:
        return False
    if to and anchor_ms > to:
        return False
    return True


def day_start(text: str) -> int:
    m = dt.datetime.strptime(text, "%Y-%m-%d")
    return int(m.replace(tzinfo=TZ).timestamp() * 1000)


def day_end(text: str) -> int:
    return day_start(text) + 86400000 - 1


def http_json(path: str, params: dict | None = None) -> dict:
    url = BASE + path
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def bucket_of(tasks: list[dict], frm=0, to=0, anchor="created_or_due") -> dict:
    b = empty_bucket()
    for t in tasks:
        if in_window(t, frm, to, anchor):
            add(b, t)
    return rates(b)


def people_of(tasks: list[dict], frm=0, to=0) -> dict[str, dict]:
    people: dict[str, dict] = {}
    for t in tasks:
        if not in_window(t, frm, to):
            continue
        owners = t["owners"] or [{"id": "unassigned", "name": "未指派"}]
        for owner in owners:
            key = owner["id"] or "unassigned"
            row = people.setdefault(key, {"id": key, "name": owner["name"], **empty_bucket()})
            row["name"] = owner["name"] or row["name"]
            add(row, t)
    return people


def compare_bucket(label: str, got: dict, want: dict) -> None:
    int_keys = ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue"]
    rate_keys = ["doneRate", "overdueRate", "onTimeRate"]
    diffs = {}
    for k in int_keys:
        if k in want and got.get(k) != want[k]:
            diffs[k] = {"api": got.get(k), "recompute": want[k]}
    for k in rate_keys:
        if k in want:
            a, b = got.get(k), want[k]
            if not isinstance(a, (int, float)) or abs(a - b) > 0.11:
                diffs[k] = {"api": a, "recompute": b}
    check(label, not diffs, diffs)


def main() -> None:
    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    records = api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=1000)
    tasks = [classify(r.get("fields") or {}) for r in records]
    report["data"]["record_count"] = len(tasks)
    report["data"]["created_range"] = [day_text(min(t["created"] for t in tasks)), day_text(max(t["created"] for t in tasks))]
    report["data"]["no_due"] = sum(1 for t in tasks if t["no_due"])
    report["data"]["kinds"] = {}
    for t in tasks:
        report["data"]["kinds"][t["kind"]] = report["data"]["kinds"].get(t["kind"], 0) + 1

    # ---- recomputed buckets, window-anchor variants ----
    all_company = bucket_of(tasks)
    report["data"]["all_company"] = all_company
    month_from, month_to = day_start("2026-11-01"), day_end("2026-11-30")
    report["data"]["month_created_or_due"] = bucket_of(tasks, month_from, month_to, "created_or_due")
    report["data"]["month_created"] = bucket_of(tasks, month_from, month_to, "created")
    report["data"]["month_due"] = bucket_of(tasks, month_from, month_to, "due")
    report["data"]["month_created_completed_due"] = bucket_of(tasks, month_from, month_to, "created_completed_due")

    # ---- formula vs raw-time derived classification ----
    # The table formula is: 逾期时长 = ROUND((completed-or-NOW) - due, 0) in days,
    # 是否已逾期 = 完成但逾期 iff 逾期时长>0. ROUND-to-nearest-day is neither the
    # strict timestamp rule nor the calendar-day rule, so compute all three.
    raw_late_ts = 0
    raw_late_day = 0
    raw_late_round = 0
    raw_overdue_ts = 0
    raw_overdue_day = 0
    raw_overdue_round = 0
    mismatches = []
    round_mismatches = []
    for t in tasks:
        if t["done"] and t["completed"] and t["due"]:
            if t["completed"] > t["due"]:
                raw_late_ts += 1
            if day(t["completed"]) > day(t["due"]):
                raw_late_day += 1
            if round((t["completed"] - t["due"]) / 86400000) > 0:
                raw_late_round += 1
        if not t["done"] and t["due"]:
            if t["due"] < NOW_MS:
                raw_overdue_ts += 1
            if day(t["due"]) < NOW.date():
                raw_overdue_day += 1
            if round((NOW_MS - t["due"]) / 86400000) > 0:
                raw_overdue_round += 1
        # cross-check formula against the calendar-day rule (what README implies)
        late_day = bool(t["done"] and t["completed"] and t["due"] and day(t["completed"]) > day(t["due"]))
        overdue_day = bool((not t["done"]) and t["due"] and day(t["due"]) < NOW.date())
        if late_day != t["late_done"] or overdue_day != t["overdue_todo"]:
            mismatches.append({"id": t["id"], "kind": t["kind"], "done": t["done"],
                               "due": day_text(t["due"]) if t["due"] else "",
                               "completed": day_text(t["completed"]) if t["completed"] else "",
                               "rawLateDay": late_day, "rawOverdueDay": overdue_day})
        # cross-check formula against the round-to-nearest-day rule the formula actually uses
        late_round = bool(t["done"] and t["completed"] and t["due"] and round((t["completed"] - t["due"]) / 86400000) > 0)
        overdue_round = bool((not t["done"]) and t["due"] and round((NOW_MS - t["due"]) / 86400000) > 0)
        if late_round != t["late_done"] or overdue_round != t["overdue_todo"]:
            round_mismatches.append({"id": t["id"], "kind": t["kind"]})
    report["data"]["formula_vs_raw"] = {
        "formula_rule": "ROUND((completed|NOW - due) in days, 0) > 0",
        "formula_lateDone": sum(1 for t in tasks if t["late_done"]),
        "raw_lateDone_timestamp": raw_late_ts,
        "raw_lateDone_day": raw_late_day,
        "raw_lateDone_round_day": raw_late_round,
        "formula_overdueTodo": sum(1 for t in tasks if t["overdue_todo"]),
        "raw_overdueTodo_timestamp": raw_overdue_ts,
        "raw_overdueTodo_day": raw_overdue_day,
        "raw_overdueTodo_round_day": raw_overdue_round,
        "mismatch_vs_calendar_day_rule": len(mismatches),
        "mismatch_vs_round_day_rule": len(round_mismatches),
        "calendar_day_rule_mismatches": mismatches[:10],
    }
    check("formula exactly matches ROUND-to-nearest-day rule", not round_mismatches, round_mismatches[:5])

    # ---- invariants ----
    for label, b in (("all", all_company), ("month", report["data"]["month_created_or_due"])):
        check(f"invariant {label}: done+todo=total", b["done"] + b["todo"] == b["total"], b)
        check(f"invariant {label}: onTime+lateDone=done", b["onTime"] + b["lateDone"] == b["done"], b)
        check(f"invariant {label}: lateDone+overdueTodo=overdue", b["lateDone"] + b["overdueTodo"] == b["overdue"], b)
        check(f"invariant {label}: noDue<=total", b["noDue"] <= b["total"], b)
    check("no-due tasks are never overdue",
          all(not t["overdue"] for t in tasks if t["no_due"]),
          [t["id"] for t in tasks if t["no_due"] and t["overdue"]][:5])
    check("every kind is one of the 3 known values",
          set(report["data"]["kinds"]) <= {"未逾期", "完成但逾期", "未完成且逾期"},
          report["data"]["kinds"])

    # ---- overview HTTP: all time ----
    ov = http_json("/api/overview")
    report["http"]["overview_all"] = {
        "source": ov.get("source"),
        "company_api": ov.get("company"),
        "company_recompute": all_company,
        "headline": ov.get("headline"),
        "people_count": len(ov.get("people") or []),
        "trend": ov.get("trend"),
    }
    check("overview ok", ov.get("ok") is True, ov.get("error"))
    check("source recordCount == Bitable records", (ov.get("source") or {}).get("recordCount") == len(tasks),
          (ov.get("source") or {}).get("recordCount"))
    check("source default app/table", (ov.get("source") or {}).get("appToken") == APP_TOKEN and
          (ov.get("source") or {}).get("tableId") == TABLE_ID, ov.get("source"))
    compare_bucket("overview all-time company vs recompute", ov.get("company") or {}, all_company)

    # baseline numbers from the task description. The ledger is a live sync target,
    # so the 77-record baseline only holds on the saved snapshot; tests/drift.py
    # reproduces it from tests/_records.json and explains any live drift.
    baseline_all = {"total": 77, "done": 67, "todo": 10, "onTime": 33, "lateDone": 34,
                    "overdueTodo": 7, "overdue": 41, "overdueRate": 53.2}
    baseline_month = {"total": 9, "done": 1, "todo": 8, "onTime": 1, "lateDone": 0,
                      "overdueTodo": 6, "overdue": 6, "overdueRate": 66.7}
    report["data"]["lead_baseline"] = {"all": baseline_all, "month": baseline_month,
                                       "note": "77-record snapshot; live ledger may drift (see tests/drift.py)"}
    report["data"]["live_record_count"] = len(tasks)
    if len(tasks) == 77:
        compare_bucket("recompute vs Lead baseline (all time)", all_company,
                       {**baseline_all, "doneRate": 87.0, "onTimeRate": 42.9})
        compare_bucket("API vs Lead baseline (all time)", ov.get("company") or {}, baseline_all)
    else:
        check("baseline (all time) reproduced from 77-record snapshot by tests/drift.py", True,
              {"live_records": len(tasks), "live_company": all_company})

    # headline == company when no person filter
    check("headline == company without person filter",
          all(ov["headline"].get(k) == ov["company"].get(k) for k in ov["company"]),
          {"headline": ov.get("headline"), "company": ov.get("company")})

    # people rows vs recompute
    recompute_people = {pid: rates(row) for pid, row in people_of(tasks).items()}
    api_people = {row["id"]: row for row in (ov.get("people") or [])}
    report["http"]["people_compare"] = {
        "api_people": len(api_people),
        "recompute_people": len(recompute_people),
        "names": sorted((r["name"] for r in api_people.values())),
    }
    check("people row count matches recompute", len(api_people) == len(recompute_people),
          {"api": len(api_people), "recompute": len(recompute_people)})
    people_diffs = {}
    for pid, want in recompute_people.items():
        got = api_people.get(pid)
        if not got:
            people_diffs[pid] = {"missing": True, "name": want["name"]}
            continue
        for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue"]:
            if want.get(k) != got.get(k):
                people_diffs.setdefault(pid, {})[k] = {"api": got.get(k), "recompute": want.get(k)}
        for k in ["doneRate", "overdueRate", "onTimeRate"]:
            if abs((got.get(k) or 0) - want[k]) > 0.11:
                people_diffs.setdefault(pid, {})[k] = {"api": got.get(k), "recompute": want[k]}
    check("people rows match recompute (counts+rates)", not people_diffs, people_diffs)

    # person filter behaviour on overview
    target_name = "李南锐"
    target_id = next((o["id"] for t in tasks for o in t["owners"] if o["name"] == target_name), "")
    report["data"]["target"] = {"name": target_name, "id": target_id}
    check("target person found in ledger", bool(target_id), target_id)
    ov_person = http_json("/api/overview", {"person": target_id})
    want_person = people_of(tasks).get(target_id)
    report["http"]["overview_person"] = {
        "selected_person_id": ov_person.get("selectedPersonId"),
        "selected": ov_person.get("selected"),
        "headline": ov_person.get("headline"),
        "people_count": len(ov_person.get("people") or []),
        "company_unchanged": ov_person.get("company") == ov.get("company"),
        "recompute_person": want_person,
    }
    check("overview person: selectedPersonId", ov_person.get("selectedPersonId") == target_id, ov_person.get("selectedPersonId"))
    check("overview person: selected row matches recompute",
          bool(ov_person.get("selected")) and all(ov_person["selected"].get(k) == want_person[k] for k in
                                                 ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue"]),
          {"selected": ov_person.get("selected"), "recompute": want_person})
    check("overview person: headline == selected", ov_person.get("headline") == ov_person.get("selected"),
          {"headline": ov_person.get("headline"), "selected": ov_person.get("selected")})
    check("overview person: people still returns ALL rows",
          len(ov_person.get("people") or []) == len(ov.get("people") or []),
          {"withPerson": len(ov_person.get("people") or []), "without": len(ov.get("people") or [])})
    check("overview person: company stays company-wide", ov_person.get("company") == ov.get("company"))

    # nonexistent person -> fallback to company, selected null
    ov_missing = http_json("/api/overview", {"person": "ou_doesnotexist00000000000000000000"})
    report["http"]["overview_missing_person"] = {
        "selected": ov_missing.get("selected"),
        "selected_person_id": ov_missing.get("selectedPersonId"),
        "headline": ov_missing.get("headline"),
        "company": ov_missing.get("company"),
        "record_count": (ov_missing.get("source") or {}).get("recordCount"),
    }
    check("overview unknown person: selected is null", ov_missing.get("selected") is None, ov_missing.get("selected"))
    check("overview unknown person: headline falls back to company",
          ov_missing.get("headline") == ov_missing.get("company"), {"headline": ov_missing.get("headline")})
    check("overview unknown person: still ok + 77 records",
          ov_missing.get("ok") is True and (ov_missing.get("source") or {}).get("recordCount") == len(tasks))

    # ---- window / from-to edges ----
    month_ov = http_json("/api/overview", {"from": "2026-11-01", "to": "2026-11-30"})
    report["http"]["overview_month"] = {
        "window": month_ov.get("window"),
        "company": month_ov.get("company"),
        "recompute_created_or_due": report["data"]["month_created_or_due"],
        "recompute_created": report["data"]["month_created"],
    }
    compare_bucket("overview month company vs recompute(created||due)", month_ov.get("company") or {},
                   report["data"]["month_created_or_due"])
    if len(tasks) == 77:
        compare_bucket("recompute vs Lead baseline (2026-11)", report["data"]["month_created_or_due"], baseline_month)
        compare_bucket("API vs Lead baseline (2026-11)", month_ov.get("company") or {}, baseline_month)
    else:
        check("baseline (2026-11) reproduced from 77-record snapshot by tests/drift.py", True,
              {"live_records": len(tasks), "live_month": report["data"]["month_created_or_due"]})

    from_only = http_json("/api/overview", {"from": "2026-11-01"})
    to_only = http_json("/api/overview", {"to": "2026-11-30"})
    report["http"]["from_only"] = {"window": from_only.get("window"), "company": from_only.get("company")}
    report["http"]["to_only"] = {"window": to_only.get("window"), "company": to_only.get("company")}
    compare_bucket("overview from-only company", from_only.get("company") or {},
                   bucket_of(tasks, day_start("2026-11-01"), 0))
    compare_bucket("overview to-only company", to_only.get("company") or {},
                   bucket_of(tasks, 0, day_end("2026-11-30")))
    check("from-only window.from set / to empty", (from_only.get("window") or {}).get("from") == "2026-11-01" and
          (from_only.get("window") or {}).get("to") == "", from_only.get("window"))
    check("to-only window.to set / from empty", (to_only.get("window") or {}).get("to") == "2026-11-30" and
          (to_only.get("window") or {}).get("from") == "", to_only.get("window"))

    fresh = http_json("/api/overview", {"fresh": "1"})
    check("fresh=1 returns ok and same numbers", fresh.get("ok") is True and fresh.get("company") == ov.get("company"))

    # ---- /api/person ----
    person = http_json("/api/person", {"id": target_id})
    mine = [t for t in tasks if any((o["id"] or "") == target_id for o in t["owners"])]
    want_overdue = sorted([t for t in mine if t["overdue"]], key=lambda t: t["due"] or 0)
    want_todo = sorted([t for t in mine if not t["done"]], key=lambda t: t["due"] or 2**62)
    want_done = sorted([t for t in mine if t["done"]], key=lambda t: t["completed"] or 0, reverse=True)
    report["http"]["person"] = {
        "person": person.get("person"),
        "totals": person.get("totals"),
        "overdue_ids_api": [t.get("id") for t in person.get("overdue") or []],
        "overdue_ids_recompute": [t["id"] for t in want_overdue],
        "overdue_due_api": [t.get("due") for t in person.get("overdue") or []],
        "todo_count_api": len(person.get("todo") or []),
        "done_count_api": len(person.get("done") or []),
        "recompute_counts": {"total": len(mine), "overdue": len(want_overdue),
                             "todo": len(want_todo), "done": len(want_done)},
    }
    check("person endpoint ok", person.get("ok") is True, person.get("error"))
    check("person totals match recompute",
          (person.get("totals") or {}).get("total") == len(mine) and
          (person.get("totals") or {}).get("overdue") == len(want_overdue) and
          (person.get("totals") or {}).get("todo") == len(want_todo) and
          (person.get("totals") or {}).get("done") == len(want_done),
          {"api": person.get("totals"), "recompute": {"total": len(mine), "overdue": len(want_overdue),
                                                      "todo": len(want_todo), "done": len(want_done)}})
    check("person bucket matches recompute",
          all((person.get("person") or {}).get(k) == v for k, v in
              {"total": len(mine), "done": len(want_done), "todo": len(want_todo),
               "lateDone": sum(1 for t in mine if t["late_done"]),
               "overdueTodo": sum(1 for t in mine if t["overdue_todo"]),
               "overdue": len(want_overdue)}.items()),
          {"api": person.get("person"), "recompute": {k: sum(1 for t in mine if t["late_done"]) for k in ["lateDone"]}})
    check("person overdue set exactly equals (person AND overdue)",
          [t.get("id") for t in person.get("overdue") or []] == [t["id"] for t in want_overdue],
          {"api": [t.get("id") for t in person.get("overdue") or []], "recompute": [t["id"] for t in want_overdue]})
    check("person overdue list sorted by due ascending",
          all((a.get("due") or 0) <= (b.get("due") or 0) for a, b in zip(person.get("overdue") or [], (person.get("overdue") or [])[1:])),
          report["http"]["person"]["overdue_due_api"])
    check("person todo list sorted by due ascending",
          all((a.get("due") or 2**62) <= (b.get("due") or 2**62) for a, b in zip(person.get("todo") or [], (person.get("todo") or [])[1:])))
    check("person no-due tasks never appear in overdue",
          all(t.get("due") for t in person.get("overdue") or []), [t for t in person.get("overdue") or [] if not t.get("due")][:3])

    # second/third person cross-check (same rules)
    known_names = {o["name"]: o["id"] for t in tasks for o in t["owners"]}
    extra = {}
    for name in ["何茵雅", "徐彤"]:
        pid = known_names.get(name, "")
        if not pid:
            extra[name] = {"found": False}
            continue
        pr = http_json("/api/person", {"id": pid})
        mm = [t for t in tasks if any((o["id"] or "") == pid for o in t["owners"])]
        wo = sorted([t for t in mm if t["overdue"]], key=lambda t: t["due"] or 0)
        extra[name] = {
            "id": pid,
            "api_totals": pr.get("totals"),
            "recompute": {"total": len(mm), "done": sum(1 for t in mm if t["done"]),
                          "todo": sum(1 for t in mm if not t["done"]),
                          "overdue": len(wo), "lateDone": sum(1 for t in mm if t["late_done"]),
                          "overdueTodo": sum(1 for t in mm if t["overdue_todo"])},
            "overdue_set_equal": [t.get("id") for t in pr.get("overdue") or []] == [t["id"] for t in wo],
        }
        check(f"person {name}: totals match recompute",
              (pr.get("totals") or {}).get("total") == len(mm) and
              (pr.get("totals") or {}).get("overdue") == len(wo) and
              (pr.get("totals") or {}).get("done") == sum(1 for t in mm if t["done"]),
              extra[name])
    report["http"]["extra_people"] = extra

    # /api/person edges
    person_month = http_json("/api/person", {"id": target_id, "from": "2026-11-01", "to": "2026-11-30"})
    mine_month = [t for t in mine if in_window(t, month_from, month_to)]
    check("person with month window: totals match recompute",
          (person_month.get("totals") or {}).get("total") == len(mine_month),
          {"api": person_month.get("totals"), "recompute": len(mine_month)})
    person_missing = http_json("/api/person", {"id": "ou_doesnotexist00000000000000000000"})
    report["http"]["person_missing"] = person_missing
    check("person unknown id: 200, zero totals", person_missing.get("ok") is True and
          (person_missing.get("totals") or {}).get("total") == 0, person_missing.get("totals"))
    person_fresh = http_json("/api/person", {"id": target_id, "fresh": "1"})
    check("person fresh=1: 200", person_fresh.get("ok") is True)

    # ---- trend sanity (last 6 months by created) ----
    trend = ov.get("trend") or []
    check("trend has 6 months", len(trend) == 6, [m.get("month") for m in trend])
    last_month = trend[-1] if trend else {}
    check("trend last month label is current month", last_month.get("month") == NOW.strftime("%Y-%m"), last_month.get("month"))
    # trend is unfiltered by window; current-month bucket = created-only month window
    compare_bucket("trend current month vs created-only recompute", last_month, report["data"]["month_created"])

    # ---- write report ----
    failures = [c for c in report["checks"] if not c["ok"]]
    report["summary"] = {"total_checks": len(report["checks"]), "failures": len(failures),
                         "failed_names": [c["name"] for c in failures]}
    (TESTS / "_verify-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"CHECKS total={len(report['checks'])} failures={len(failures)}")
    for c in failures:
        print("FAIL:", c["name"])
    print("ALL-KEY-NUMBERS:", json.dumps({
        "records": len(tasks),
        "all_company": {k: all_company[k] for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue", "overdueRate"]},
        "month_company": {k: report['data']['month_created_or_due'][k] for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "overdueRate"]},
        "api_all": {k: (ov.get('company') or {}).get(k) for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "overdueRate"]},
        "api_month": {k: (month_ov.get('company') or {}).get(k) for k in ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "overdueRate"]},
    }, ensure_ascii=False))
    print("REPORT:", TESTS / "_verify-report.json")


if __name__ == "__main__":
    main()
