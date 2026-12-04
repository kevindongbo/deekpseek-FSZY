"""Independent verification of the task-stats overdue fix (all-day deadline) and per-person
four-quadrant groups.

Read-only. Recomputes from the live Bitable ledger with the plugin's stated rules:
  allDay   = due > 0 and due % 86400000 == 0
  deadline = local 23:59:59.999 of that UTC calendar date when allDay, else the raw due
  lateDone = done and completed > deadline
  overdueTodo = not done and now > deadline
  selfDone(person) = task.done or person in 任务已完成人员
  ownLate = selfDone and lateDone; ownBlocked = selfDone and overdue and not lateDone
  ownOverdue = not selfDone and overdue
Then compares company/person/API and checks the client's folding-group implementation.

Usage (cwd = feishu-deepseek-bot):
  .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\overtime.py [origin]
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BOT = Path(r"D:\deepseek工作\feishu-deepseek-bot")
TESTS = Path(r"D:\deepseek工作\task-stats\tests")
ORIGIN = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TASKSTATS_ORIGIN", "http://127.0.0.1:61380")
BASE = ORIGIN.rstrip("/") + "/plugins/task-stats"
APP_TOKEN = os.environ.get("FEISHU_TASKSTATS_APP_TOKEN") or "FpPXbPlBMaEAFnsCgxecpwUNn1c"
TABLE_ID = os.environ.get("FEISHU_TASKSTATS_TABLE_ID") or "tblruosl6oChmwaP"
TZ = dt.timezone(dt.timedelta(hours=8))
DAY = 86400000
MONTH_FROM, MONTH_TO = "2026-11-01", "2026-11-17"

sys.path.insert(0, str(BOT))
os.chdir(BOT)
from config import load_config  # noqa: E402
from feishu_api import FeishuAPI  # noqa: E402

F_STATUS, F_KIND = "任务完成状态", "是否已逾期"
F_DUE, F_COMPLETED, F_CREATED = "截止时间", "完成时间", "创建时间"
F_ID, F_TITLE, F_OWNERS = "任务 ID", "任务标题", "负责人"
F_FINISHERS, F_MODE = "任务已完成人员", "任务完成方式"

report: dict = {"origin": ORIGIN, "checks": [], "people": [], "persons": []}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    if not ok:
        print("FAIL:", name)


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
    if isinstance(v, (int, float)):
        return v != 0
    return text_of(v).strip().lower() in ("true", "1", "是")


def people_of(v) -> list[dict]:
    out = []
    if not isinstance(v, list):
        return out
    for item in v:
        if isinstance(item, dict):
            pid = str(item.get("id") or item.get("open_id") or "")
            name = str(item.get("name") or item.get("en_name") or pid or "")
        else:
            pid, name = "", text_of(item)
        if name:
            out.append({"id": pid, "name": name})
    return out


def deadline_of(due: int) -> tuple[int, bool]:
    if not due:
        return 0, False
    all_day = due % DAY == 0
    if not all_day:
        return due, False
    utc = dt.datetime.fromtimestamp(due / 1000, tz=dt.timezone.utc)
    end_local = dt.datetime(utc.year, utc.month, utc.day, 23, 59, 59, 999000, tzinfo=TZ)
    return int(end_local.timestamp() * 1000), True


def day_text(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, tz=TZ).strftime("%Y-%m-%d")


def day_start(text: str) -> int:
    m = dt.datetime.strptime(text[:10], "%Y-%m-%d")
    return int(m.replace(tzinfo=TZ).timestamp() * 1000)


def day_end(text: str) -> int:
    return day_start(text) + DAY - 1


def normalize(raw: dict, now_ms: int) -> dict:
    f = raw.get("fields") or {}
    done = done_of(f.get(F_STATUS))
    due = ts(f.get(F_DUE))
    completed = ts(f.get(F_COMPLETED))
    created = ts(f.get(F_CREATED))
    formula_kind = text_of(f.get(F_KIND)).strip()
    deadline, all_day = deadline_of(due)
    late_done = bool(done and deadline > 0 and completed > 0 and completed > deadline)
    overdue_todo = bool((not done) and deadline > 0 and now_ms > deadline)
    return {
        "id": text_of(f.get(F_ID)) or raw.get("record_id", ""),
        "title": text_of(f.get(F_TITLE)),
        "done": done,
        "due": due,
        "completed": completed,
        "created": created,
        "deadline": deadline,
        "allDay": all_day,
        "lateDone": late_done,
        "overdueTodo": overdue_todo,
        "overdue": late_done or overdue_todo,
        "onTime": done and not late_done,
        "noDue": not due,
        "formulaKind": formula_kind,
        "owners": people_of(f.get(F_OWNERS)),
        "finishers": people_of(f.get(F_FINISHERS)),
        "mode": text_of(f.get(F_MODE)).strip(),
    }


def empty_bucket():
    return {"total": 0, "done": 0, "todo": 0, "onTime": 0, "lateDone": 0, "overdueTodo": 0,
            "overdue": 0, "noDue": 0, "ownDone": 0, "ownLate": 0, "ownBlocked": 0, "ownOverdue": 0}


def add_task(b, t):
    b["total"] += 1
    if t["done"]:
        b["done"] += 1
    else:
        b["todo"] += 1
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
    dated = total - b["noDue"]
    out["doneRate"] = round(b["done"] / total * 100, 1) if total else 0
    out["overdueRate"] = round(b["overdue"] / total * 100, 1) if total else 0
    out["overdueRateDated"] = round(b["overdue"] / dated * 100, 1) if dated > 0 else 0
    out["onTimeRate"] = round(b["onTime"] / total * 100, 1) if total else 0
    out["ownDoneRate"] = round(b["ownDone"] / total * 100, 1) if total else 0
    out["ownLateRate"] = round(b["ownLate"] / total * 100, 1) if total else 0
    out["ownOpenOverdueRate"] = round(b["ownOverdue"] / total * 100, 1) if total else 0
    out["ownOverdueRate"] = round((b["ownLate"] + b["ownOverdue"]) / total * 100, 1) if total else 0
    out["ownOverdueAll"] = b["ownLate"] + b["ownOverdue"]
    return out


def in_window(t, frm, to):
    if not frm and not to:
        return True
    anchor = t["created"] or t["due"] or 0
    if not anchor:
        return False
    if frm and anchor < frm:
        return False
    if to and anchor > to:
        return False
    return True


def self_done(t, pid):
    return any((p["id"] or "") == pid for p in t["finishers"]) or t["done"]


def add_personal(b, t, pid):
    mine = self_done(t, pid)
    if mine:
        b["ownDone"] += 1
        if t["lateDone"]:
            b["ownLate"] += 1
        elif t["overdue"]:
            b["ownBlocked"] += 1
    elif t["overdue"]:
        b["ownOverdue"] += 1


def person_bucket(tasks, pid, frm=0, to=0, now_ms=0):
    b = empty_bucket()
    for t in tasks:
        if not in_window(t, frm, to):
            continue
        belongs = (len(t["owners"]) == 0) if pid == "unassigned" else any((o["id"] or "") == pid for o in t["owners"])
        if not belongs:
            continue
        add_task(b, t)
        add_personal(b, t, pid)
    return rates(b)


def all_ids(tasks):
    ids = {}
    for t in tasks:
        if not t["owners"]:
            ids.setdefault("unassigned", "未指派")
        for o in t["owners"]:
            if o["id"]:
                ids.setdefault(o["id"], o["name"])
    return ids


def http_json(path, params=None):
    url = BASE + path
    clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    with urllib.request.urlopen(url, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compare(label, got, want, keys, tol=0.11):
    diffs = {}
    for k in keys:
        a, b = got.get(k), want.get(k)
        if isinstance(b, float):
            if not isinstance(a, (int, float)) or abs(a - b) > tol:
                diffs[k] = {"api": a, "want": b}
        elif a != b:
            diffs[k] = {"api": a, "want": b}
    check(label, not diffs, diffs)


def main():
    now_ms = int(time.time() * 1000)
    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    raw = api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=1000)
    tasks = [normalize(r, now_ms) for r in raw]
    ids = all_ids(tasks)
    frm, to = day_start(MONTH_FROM), day_end(MONTH_TO)
    report["record_count"] = len(tasks)
    report["window"] = {"from": MONTH_FROM, "to": MONTH_TO}
    report["all_day_count_all"] = sum(1 for t in tasks if t["allDay"])
    report["modes"] = {}
    for t in tasks:
        report["modes"][t["mode"] or "(empty)"] = report["modes"].get(t["mode"] or "(empty)", 0) + 1

    # ---------- company recompute ----------
    all_b = empty_bucket()
    for t in tasks:
        add_task(all_b, t)
    all_b = rates(all_b)
    month_b = empty_bucket()
    for t in tasks:
        if in_window(t, frm, to):
            add_task(month_b, t)
    month_b = rates(month_b)
    report["company_all"] = all_b
    report["company_month"] = month_b
    ov = http_json("/api/overview")
    ov_month = http_json("/api/overview", {"from": MONTH_FROM, "to": MONTH_TO})
    report["api_company_all"] = ov.get("company")
    report["api_company_month"] = ov_month.get("company")
    check("recordCount matches Bitable", (ov.get("source") or {}).get("recordCount") == len(tasks),
          {"api": (ov.get("source") or {}).get("recordCount"), "live": len(tasks)})
    company_keys = ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue",
                    "doneRate", "overdueRate", "onTimeRate", "overdueRateDated"]
    compare("company all-time matches independent recompute", ov.get("company") or {}, all_b, company_keys)
    compare("company 2026-11 (to 11-17) matches independent recompute", ov_month.get("company") or {}, month_b, company_keys)
    check("company month == Lead baseline 65/25/2",
          (ov_month.get("company") or {}).get("total") == 65 and
          (ov_month.get("company") or {}).get("lateDone") == 25 and
          (ov_month.get("company") or {}).get("overdueTodo") == 2,
          {k: (ov_month.get("company") or {}).get(k) for k in ("total", "lateDone", "overdueTodo")})
    # company task-level self-consistency
    for label, b in (("all", ov.get("company") or {}), ("month", ov_month.get("company") or {})):
        check(f"company {label}: done+onTime+lateDone relation", b.get("done") == (b.get("onTime") or 0) + (b.get("lateDone") or 0), b)
        check(f"company {label}: overdue=lateDone+overdueTodo", b.get("overdue") == (b.get("lateDone") or 0) + (b.get("overdueTodo") or 0), b)
        check(f"company {label}: total=done+todo", b.get("total") == (b.get("done") or 0) + (b.get("todo") or 0), b)
        check(f"company {label}: onTime+lateDone<=done", (b.get("onTime") or 0) + (b.get("lateDone") or 0) <= (b.get("done") or 0), b)
        check(f"company {label}: own* fields zero", all((b.get(k) or 0) == 0 for k in
              ("ownDone", "ownLate", "ownBlocked", "ownOverdue", "ownOverdueAll")), b)

    # ---------- formula vs new deadline rule ----------
    formula_late = [t for t in tasks if t["formulaKind"] == "完成但逾期"]
    computed_late = [t for t in tasks if t["lateDone"]]
    false_late = []
    for t in formula_late:
        if not t["lateDone"]:
            false_late.append({
                "id": t["id"], "title": t["title"], "allDay": t["allDay"],
                "due": day_text(t["due"]) if t["due"] else "",
                "completed": day_text(t["completed"]) if t["completed"] else "",
                "deadline": day_text(t["deadline"]) if t["deadline"] else "",
                "formulaKind": t["formulaKind"],
            })
    formula_not_late = [t for t in tasks if t["done"] and t["formulaKind"] != "完成但逾期"]
    computed_not_late = []
    for t in formula_not_late:
        if t["lateDone"]:
            computed_not_late.append({"id": t["id"], "allDay": t["allDay"],
                                      "due": day_text(t["due"]) if t["due"] else "",
                                      "completed": day_text(t["completed"]) if t["completed"] else "",
                                      "formulaKind": t["formulaKind"]})
    report["formula_vs_new_rule"] = {
        "formula_lateDone": len(formula_late),
        "new_lateDone": len(computed_late),
        "formula_says_late_but_new_not": len(false_late),
        "formula_says_ok_but_new_late": len(computed_not_late),
        "false_late_examples": false_late[:10],
        "new_late_examples": computed_not_late[:5],
    }
    check("new rule flags fewer lateDone than the Bitable formula (all-day same-day cases)",
          len(computed_late) < len(formula_late), {"formula": len(formula_late), "new": len(computed_late)})
    check("every formula-false-positive is an all-day task completed on its due date",
          all(x["allDay"] and x["due"] == x["completed"] for x in false_late),
          false_late[:10])

    # ---------- people[] comparison ----------
    api_people = {p.get("id"): p for p in (ov_month.get("people") or [])}
    recompute = {pid: person_bucket(tasks, pid, frm, to) for pid in ids}
    people_keys = ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue",
                   "ownDone", "ownLate", "ownBlocked", "ownOverdue",
                   "ownDoneRate", "ownLateRate", "ownOpenOverdueRate", "ownOverdueRate", "ownOverdueAll"]
    people_diffs = {}
    for pid, want in recompute.items():
        got = api_people.get(pid)
        if not got:
            people_diffs[pid] = {"missing": True, "name": ids[pid]}
            continue
        for k in people_keys:
            a, b = got.get(k), want.get(k)
            bad = (abs(a - b) > 0.11) if isinstance(b, float) else (a != b)
            if bad:
                people_diffs.setdefault(pid, {})[k] = {"api": a, "want": b}
    check("overview people[] matches independent personal buckets (all people)", not people_diffs, people_diffs)
    order = sorted(recompute.items(), key=lambda kv: -kv[1]["total"])[:10]
    report["people"] = [{
        "id": pid, "name": ids[pid], "total": w["total"], "done": w["done"],
        "ownDone": w["ownDone"], "ownLate": w["ownLate"], "ownBlocked": w["ownBlocked"],
        "ownOverdue": w["ownOverdue"], "ownOverdueRate": w["ownOverdueRate"],
        "api_total": (api_people.get(pid) or {}).get("total"),
        "api_ownDone": (api_people.get(pid) or {}).get("ownDone"),
        "api_ownLate": (api_people.get(pid) or {}).get("ownLate"),
        "api_ownOverdue": (api_people.get(pid) or {}).get("ownOverdue"),
        "match": all((api_people.get(pid) or {}).get(k) == w[k]
                     for k in ("total", "ownDone", "ownLate", "ownOverdue")),
    } for pid, w in order]

    # Lead-quoted spot numbers
    for name, want in {"何思漫": (20, 20, 13, 0, 0), "李南锐": (65, 57, 25, 0, 2), "黄韦": (17, 17, 15, 0, 0)}.items():
        pid = next((k for k, v in ids.items() if v == name), None)
        w = recompute.get(pid)
        detail = w and (w["total"], w["ownDone"], w["ownLate"], w["ownBlocked"], w["ownOverdue"])
        check(f"Lead-quoted {name} total/ownDone/ownLate/ownBlocked/ownOverdue == {want}", detail == want, detail)

    # ---------- /api/person: four mutually exclusive groups ----------
    GROUPS = ("overdueDone", "overdueOpen", "onTimeDone", "onTimeOpen")
    TOTALS = {"total", "ownDone", "ownLate", "myOverdue", "myOpen", "taskOverdue", "taskDone"}
    failures = []
    spot_names = {"何思漫", "李南锐", "黄韦"}
    for pid, want in recompute.items():
        extra = http_json("/api/person", {"id": pid, "from": MONTH_FROM, "to": MONTH_TO})
        mine = [t for t in tasks if in_window(t, frm, to) and
                ((len(t["owners"]) == 0) if pid == "unassigned" else any((o["id"] or "") == pid for o in t["owners"]))]
        want_groups = {
            "overdueDone": [t for t in mine if t["overdue"] and self_done(t, pid)],
            "overdueOpen": [t for t in mine if t["overdue"] and not self_done(t, pid)],
            "onTimeDone": [t for t in mine if (not t["overdue"]) and self_done(t, pid)],
            "onTimeOpen": [t for t in mine if (not t["overdue"]) and not self_done(t, pid)],
        }
        groups = extra.get("groups") or {}
        totals = extra.get("totals") or {}
        person = extra.get("person") or {}
        problems = {}
        if set(totals.keys()) != TOTALS:
            problems["totals.keys"] = sorted(totals.keys())
        all_ids_mine = sorted(t["id"] for t in mine)
        union = []
        for g in GROUPS:
            api_ids = [x.get("id") for x in groups.get(g) or []]
            want_ids = [t["id"] for t in want_groups[g]]
            if sorted(api_ids) != sorted(want_ids):
                problems[f"{g}.set"] = {"api": sorted(api_ids), "want": sorted(want_ids)}
            union.extend(api_ids)
        if len(union) != len(set(union)):
            problems["groups_overlap"] = True
        if sorted(set(union)) != all_ids_mine:
            problems["groups_union"] = {"api": len(set(union)), "want": len(all_ids_mine)}
        expect = {
            "total": len(mine), "ownDone": want["ownDone"], "ownLate": want["ownLate"],
            "myOverdue": len(want_groups["overdueOpen"]), "myOpen": len(want_groups["onTimeOpen"]),
            "taskOverdue": want["overdue"], "taskDone": want["done"],
        }
        if totals != expect:
            problems["totals"] = {"api": totals, "want": expect}
        for k in ("ownDone", "ownLate", "ownBlocked", "ownOverdue", "ownOverdueAll",
                  "ownDoneRate", "ownOverdueRate"):
            a, b = person.get(k), want.get(k)
            bad = (abs(a - b) > 0.11) if isinstance(b, float) else (a != b)
            if bad:
                problems[f"person.{k}"] = {"api": a, "want": b}
        if len(groups.get("overdueDone") or []) - want["ownLate"] != want["ownBlocked"]:
            problems["blocked_count"] = {"overdueDone": len(groups.get("overdueDone") or []),
                                         "ownLate": want["ownLate"], "ownBlocked": want["ownBlocked"]}
        # legacy aliases
        for old, new in (("overdue", "overdueOpen"), ("overdueOthers", "overdueDone"),
                         ("open", "onTimeOpen"), ("done", "onTimeDone")):
            if [x.get("id") for x in extra.get(old) or []] != [x.get("id") for x in groups.get(new) or []]:
                problems[f"legacy.{old}"] = True
        # ordering: overdue* by deadline asc, onTimeDone by completed desc, onTimeOpen by deadline asc
        def deadlines(g):
            by_id = {t["id"]: t["deadline"] for t in mine}
            return [by_id.get(x.get("id"), 0) for x in groups.get(g) or []]
        def completed(g):
            by_id = {t["id"]: t["completed"] for t in mine}
            return [by_id.get(x.get("id"), 0) for x in groups.get(g) or []]
        for g in ("overdueDone", "overdueOpen", "onTimeOpen"):
            seq = deadlines(g)
            if seq != sorted(seq):
                problems[f"{g}.order_deadline"] = seq
        seqc = completed("onTimeDone")
        if seqc != sorted(seqc, reverse=True):
            problems["onTimeDone.order_completed"] = seqc
        report["persons"].append({
            "id": pid, "name": ids[pid], "totals": totals,
            "groups": {g: len(groups.get(g) or []) for g in GROUPS}, "problems": problems,
        })
        if ids[pid] in spot_names or problems:
            pass
        if problems:
            failures.append({"id": pid, "name": ids[pid], "problems": problems})
    check("/api/person four groups match independent recompute for ALL people", not failures, failures[:3])

    # ---------- 何思漫 detail ----------
    he_id = next((k for k, v in ids.items() if v == "何思漫"), None)
    he = http_json("/api/person", {"id": he_id, "from": MONTH_FROM, "to": MONTH_TO})
    he_groups = he.get("groups") or {}
    he_person = he.get("person") or {}
    he_mine = [t for t in tasks if in_window(t, frm, to) and any((o["id"] or "") == he_id for o in t["owners"])]
    ontime_done = [t for t in he_mine if (not t["overdue"]) and self_done(t, he_id)]
    report["he_siman"] = {
        "person": he_person, "totals": he.get("totals"),
        "groups": {g: len(he_groups.get(g) or []) for g in GROUPS},
        "onTimeDone_count_recompute": len(ontime_done),
        "onTimeDone_samples": [{
            "id": t["id"], "title": t["title"], "allDay": t["allDay"],
            "dueText": day_text(t["due"]) if t["due"] else "",
            "completedText": day_text(t["completed"]) if t["completed"] else "",
            "due": t["due"], "completed": t["completed"], "deadline": t["deadline"],
            "completed_le_deadline": (not t["completed"]) or t["completed"] <= t["deadline"],
            "lateDone": t["lateDone"], "formulaKind": t["formulaKind"],
        } for t in ontime_done[:3]],
        "formula_late_of_hers": sum(1 for t in he_mine if t["formulaKind"] == "完成但逾期"),
        "new_ownLate": he_person.get("ownLate"),
    }
    check("何思漫 month total=20 / ownDone=20 / ownLate=13 / ownBlocked=0 / ownOverdue=0",
          (he_person.get("total") == 20 and he_person.get("ownDone") == 20 and
           he_person.get("ownLate") == 13 and he_person.get("ownBlocked") == 0 and
           he_person.get("ownOverdue") == 0), he_person)
    check("何思漫 onTimeDone group count == 20-13-0 = 7",
          len(he_groups.get("onTimeDone") or []) == 7,
          {"group": len(he_groups.get("onTimeDone") or []), "person": he_person})
    check("何思漫 sample on-time tasks: completed <= deadline",
          all(s["completed_le_deadline"] and not s["lateDone"] for s in report["he_siman"]["onTimeDone_samples"]),
          report["he_siman"]["onTimeDone_samples"])

    # ---------- client static review ----------
    client = (TESTS.parent / "client.js").read_text(encoding="utf-8")
    readme = (TESTS.parent / "README.md").read_text(encoding="utf-8")
    for key in ["group.overdueOpen", "group.overdueDone", "group.onTimeOpen", "group.onTimeDone",
                "hint.onTimeBlocked", "col.ownLate", "col.ownOpenOverdue", "card.ownOverdueMix"]:
        check(f"locale key {key} in ZH+EN", client.count(f"'{key}':") >= 2, client.count(f"'{key}':"))
    check("fold: only the last group defaults collapsed",
          "Group('group.onTimeDone', data.groups && data.groups.onTimeDone, '', false)" in client and
          all(f"Group('group.{g}', data.groups && data.groups.{g}, 'overdue', true)" in client
              for g in ("overdueOpen", "overdueDone")) and
          "Group('group.onTimeOpen', data.groups && data.groups.onTimeOpen, '', true)" in client)
    check("fold: group header exposes aria-expanded toggling", "'aria-expanded': open" in client and "setOpen(!open)" in client)
    check("group items carry stable React keys", "key: task.id" in client)
    check("drawer mini: total / ownDone / total-ownDone / ownOverdueAll",
          "person.total - person.ownDone" in client and "person.ownOverdueAll || ((person.ownLate || 0) + (person.ownOverdue || 0))" in client)
    # Group() is invoked as a plain function but uses useState -> conditional hook count
    direct_group_calls = len(re.findall(r"\bGroup\('group\.", client))
    component_group_calls = len(re.findall(r"h\(Group\b", client))
    report["group_hook_analysis"] = {
        "direct_group_calls": direct_group_calls,
        "component_group_calls": component_group_calls,
        "group_uses_useState": "useState(defaultOpen" in client,
        "drawer_conditional_render": "!data" in client and "Group('group.overdueOpen'" in client,
    }
    check("Group is rendered as a component (h(Group,...)) so its useState is legal",
          component_group_calls >= 4, report["group_hook_analysis"])
    check("README documents the new four groups and on-time-blocked rule",
          all(x in readme for x in ("任务逾期 · 我未完成", "任务逾期 · 我已完成", "任务未逾期 · 我未完成", "任务未逾期 · 我已完成")),
          {"readme_len": len(readme)})

    errors = [c for c in report["checks"] if not c["ok"]]
    report["summary"] = {"checks": len(report["checks"]), "failures": [c["name"] for c in errors]}
    (TESTS / "_overtime-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OVERTIME checks={len(report['checks'])} failures={len(errors)}")
    for c in errors:
        print("FAIL:", c["name"])
    print("SUMMARY:", json.dumps({"records": len(tasks), "company_month": month_b,
                                  "he_siman": {"person": report['he_siman']['person'], "groups": report['he_siman']['groups']},
                                  "failures": report["summary"]["failures"]}, ensure_ascii=False))
    print("REPORT:", TESTS / "_overtime-report.json")


if __name__ == "__main__":
    main()
