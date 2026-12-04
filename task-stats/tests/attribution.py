"""Independent verification of the per-person attribution semantics (ownDone/ownOverdue).

Read-only. Recomputes from the live Bitable ledger:
  selfDone(task, person) = task.done OR person in 「任务已完成人员」
  ownDone     = count of person's tasks where selfDone
  ownOverdue  = count of person's tasks where task.overdue AND NOT selfDone
Then compares with /api/overview people[] (all rows incl 未指派) and /api/person for
every person, including the overdue[] / overdueOthers[] partition.

Usage: .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\attribution.py
"""

from __future__ import annotations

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

sys.path.insert(0, str(BOT))
os.chdir(BOT)
from config import load_config  # noqa: E402
from feishu_api import FeishuAPI  # noqa: E402

F_STATUS, F_KIND = "任务完成状态", "是否已逾期"
F_DUE, F_COMPLETED, F_CREATED = "截止时间", "完成时间", "创建时间"
F_ID, F_TITLE, F_OWNERS = "任务 ID", "任务标题", "负责人"
F_FINISHERS, F_MODE = "任务已完成人员", "任务完成方式"

BASELINE = {
    "all": {"total": 78, "done": 69, "todo": 9, "onTime": 35, "lateDone": 34,
            "overdueTodo": 7, "overdue": 41, "noDue": 23, "overdueRate": 52.6},
    "month": {"total": 10, "done": 3, "todo": 7, "onTime": 3, "lateDone": 0,
              "overdueTodo": 6, "overdue": 6, "noDue": 1, "overdueRate": 60.0},
}
QUOTED = {"李南锐": (72, 64, 7), "何茵雅": (11, 7, 4), "黄韦": (20, 20, 0)}

report: dict = {"checks": [], "people": [], "person_endpoints": []}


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
    return text_of(v).strip().lower() in ("true", "1")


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


def normalize(raw: dict) -> dict:
    f = raw.get("fields") or {}
    done = done_of(f.get(F_STATUS))
    kind = text_of(f.get(F_KIND)).strip()
    return {
        "id": text_of(f.get(F_ID)) or raw.get("record_id", ""),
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
        "owners": people_of(f.get(F_OWNERS)),
        "finishers": people_of(f.get(F_FINISHERS)),
        "mode": text_of(f.get(F_MODE)).strip(),
    }


def empty_bucket():
    return {"total": 0, "done": 0, "todo": 0, "onTime": 0, "lateDone": 0,
            "overdueTodo": 0, "overdue": 0, "noDue": 0, "ownDone": 0, "ownOverdue": 0}


def add_task(bucket, task):
    bucket["total"] += 1
    if task["done"]:
        bucket["done"] += 1
    else:
        bucket["todo"] += 1
    if task["onTime"]:
        bucket["onTime"] += 1
    if task["lateDone"]:
        bucket["lateDone"] += 1
    if task["overdueTodo"]:
        bucket["overdueTodo"] += 1
    if task["overdue"]:
        bucket["overdue"] += 1
    if task["noDue"]:
        bucket["noDue"] += 1


def rates(b):
    out = dict(b)
    total = b["total"] or 0
    for key, num in (("doneRate", "done"), ("overdueRate", "overdue"),
                     ("ownDoneRate", "ownDone"), ("ownOverdueRate", "ownOverdue"),
                     ("onTimeRate", "onTime")):
        out[key] = round(b[num] / total * 100, 1) if total else 0
    return out


def self_done(task, pid: str) -> bool:
    if any((p["id"] or "") == pid for p in task["finishers"]):
        return True
    return task["done"]


def in_window(task, frm, to):
    if not frm and not to:
        return True
    anchor = task["created"] or task["due"] or 0
    if not anchor:
        return False
    if frm and anchor < frm:
        return False
    if to and anchor > to:
        return False
    return True


def day_start(text):
    import datetime as dt
    if not text:
        return 0
    m = dt.datetime.strptime(text[:10], "%Y-%m-%d")
    return int(m.replace(tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)


def day_end(text):
    s = day_start(text)
    return s + 86400000 - 1 if s else 0


def http_json(path, params=None):
    url = BASE + path
    clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    with urllib.request.urlopen(url, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def person_bucket(tasks, pid, frm=0, to=0):
    b = empty_bucket()
    for task in tasks:
        if not in_window(task, frm, to):
            continue
        if pid == "unassigned":
            belongs = len(task["owners"]) == 0
        else:
            belongs = any((o["id"] or "") == pid for o in task["owners"])
        if not belongs:
            continue
        add_task(b, task)
        if self_done(task, pid):
            b["ownDone"] += 1
        elif task["overdue"]:
            b["ownOverdue"] += 1
    return rates(b)


def all_person_ids(tasks):
    ids = {}
    for task in tasks:
        if not task["owners"]:
            ids.setdefault("unassigned", "未指派")
        for o in task["owners"]:
            if o["id"]:
                ids.setdefault(o["id"], o["name"])
    return ids


def compare_bucket(label, api, want, keys):
    diffs = {}
    for k in keys:
        a, b = api.get(k), want.get(k)
        if isinstance(b, float):
            if not isinstance(a, (int, float)) or abs(a - b) > 0.11:
                diffs[k] = {"api": a, "want": b}
        elif a != b:
            diffs[k] = {"api": a, "want": b}
    check(label, not diffs, diffs)


def main():
    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    raw = api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=1000)
    tasks = [normalize(r) for r in raw]
    report["record_count"] = len(tasks)
    report["modes"] = {}
    for t in tasks:
        report["modes"][t["mode"] or "(empty)"] = report["modes"].get(t["mode"] or "(empty)", 0) + 1
    report["partial_finisher_tasks"] = sum(1 for t in tasks if (not t["done"]) and t["finishers"])
    report["orsign_done_without_all_finishers"] = sum(
        1 for t in tasks if t["mode"] == "或签任务" and t["done"] and len(t["finishers"]) < len(t["owners"]))

    # ---------- company task-level baseline unchanged ----------
    allb = empty_bucket()
    for t in tasks:
        add_task(allb, t)
    allb = rates(allb)
    month_from, month_to = day_start("2026-11-01"), day_end("2026-11-30")
    monthb = empty_bucket()
    for t in tasks:
        if in_window(t, month_from, month_to):
            add_task(monthb, t)
    monthb = rates(monthb)
    report["company_all"] = allb
    report["company_month"] = monthb
    for key, want in BASELINE["all"].items():
        check(f"company all {key} unchanged ({want})", allb.get(key) == want, {"got": allb.get(key)})
    for key, want in BASELINE["month"].items():
        check(f"company month {key} unchanged ({want})", monthb.get(key) == want, {"got": monthb.get(key)})
    ov = http_json("/api/overview")
    ov_month = http_json("/api/overview", {"from": "2026-11-01", "to": "2026-11-30"})
    check("API recordCount == Bitable records", (ov.get("source") or {}).get("recordCount") == len(tasks),
          {"api": (ov.get("source") or {}).get("recordCount"), "live": len(tasks)})
    compare_bucket("API company all matches baseline", ov.get("company") or {}, BASELINE["all"],
                   list(BASELINE["all"].keys()))
    compare_bucket("API company month matches baseline", ov_month.get("company") or {}, BASELINE["month"],
                   list(BASELINE["month"].keys()))

    # ---------- independent per-person buckets vs overview people[] ----------
    ids = all_person_ids(tasks)
    recompute = {pid: person_bucket(tasks, pid) for pid in ids}
    api_people = {p.get("id"): p for p in (ov.get("people") or [])}
    check("people row count matches independent people", len(api_people) == len(recompute),
          {"api": len(api_people), "recompute": len(recompute)})
    people_diffs = {}
    keys = ["total", "done", "ownDone", "ownOverdue", "overdue", "ownDoneRate", "ownOverdueRate", "doneRate", "overdueRate"]
    for pid, want in recompute.items():
        got = api_people.get(pid)
        if not got:
            people_diffs[pid] = {"missing": True, "name": ids[pid]}
            continue
        for k in keys:
            a, b = got.get(k), want[k]
            bad = (abs(a - b) > 0.11) if isinstance(b, float) else (a != b)
            if bad:
                people_diffs.setdefault(pid, {})[k] = {"api": a, "want": b}
    check("overview people[] matches independent ownDone/ownOverdue for ALL people", not people_diffs, people_diffs)

    # per-person table (at least 8 + unassigned)
    order = sorted(recompute.items(), key=lambda kv: -kv[1]["total"])[:12]
    table = []
    for pid, want in order:
        row = {"id": pid, "name": ids[pid], "total": want["total"], "taskDone": want["done"],
               "ownDone": want["ownDone"], "ownOverdue": want["ownOverdue"],
               "taskOverdue": want["overdue"], "ownDoneRate": want["ownDoneRate"],
               "ownOverdueRate": want["ownOverdueRate"]}
        api_row = api_people.get(pid) or {}
        row["api_total"] = api_row.get("total")
        row["api_ownDone"] = api_row.get("ownDone")
        row["api_ownOverdue"] = api_row.get("ownOverdue")
        row["match"] = all(row["api_" + k] == row[src] for k, src in
                           [("total", "total"), ("ownDone", "ownDone"), ("ownOverdue", "ownOverdue")])
        table.append(row)
    report["people"] = table
    report["unassigned"] = recompute.get("unassigned")

    # Lead-quoted numbers
    for name, (total, own_done, own_overdue) in QUOTED.items():
        pid = next((k for k, v in ids.items() if v == name), None)
        got = recompute.get(pid) if pid else None
        check(f"quoted {name} {total}/{own_done}/{own_overdue} matches independent recalculation",
              bool(got) and got["total"] == total and got["ownDone"] == own_done and got["ownOverdue"] == own_overdue,
              {"recompute": got and {k: got[k] for k in ("total", "ownDone", "ownOverdue")}})

    # ---------- /api/person for every person: four mutually exclusive groups ----------
    FOUR = ["overdue", "open", "overdueOthers", "done"]
    TOTALS_KEYS = {"total", "ownDone", "myOverdue", "myOpen", "taskOverdue", "taskDone"}
    failures = []
    spot = {"李南锐": None, "何茵雅": None, "黄韦": None}
    for pid, want in recompute.items():
        try:
            extra = http_json("/api/person", {"id": pid})
        except Exception as exc:  # noqa: BLE001
            failures.append({"id": pid, "error": str(exc)})
            continue
        mine = [t for t in tasks
                if (len(t["owners"]) == 0 if pid == "unassigned" else any((o["id"] or "") == pid for o in t["owners"]))]
        want_groups = {
            "overdue": sorted(t["id"] for t in mine if t["overdue"] and not self_done(t, pid)),
            "open": sorted(t["id"] for t in mine if (not t["overdue"]) and not self_done(t, pid)),
            "overdueOthers": sorted(t["id"] for t in mine if t["overdue"] and self_done(t, pid)),
            "done": sorted(t["id"] for t in mine if (not t["overdue"]) and self_done(t, pid)),
        }
        api_groups = {g: [t.get("id") for t in extra.get(g) or []] for g in FOUR}
        totals = extra.get("totals") or {}
        person = extra.get("person") or {}
        problems = {}

        # old todo must be gone from the person payload
        if "todo" in extra:
            problems["legacy_todo_field"] = True
        if "todo" in totals:
            problems["legacy_totals_todo"] = True
        if set(totals.keys()) != TOTALS_KEYS:
            problems["totals.keys"] = sorted(totals.keys())

        # group sets + strict partition
        for g in FOUR:
            if sorted(api_groups[g]) != want_groups[g]:
                problems[f"{g}_set"] = {"api": sorted(api_groups[g]), "want": want_groups[g]}
        union = [x for g in FOUR for x in api_groups[g]]
        want_all = sorted(t["id"] for t in mine)
        if len(union) != len(set(union)):
            problems["groups_overlap"] = True
        if sorted(set(union)) != want_all:
            problems["groups_union"] = {"api_count": len(set(union)), "want_count": len(want_all)}
        if sum(len(api_groups[g]) for g in FOUR) != totals.get("total"):
            problems["groups_sum_ne_total"] = {"sum": sum(len(api_groups[g]) for g in FOUR),
                                               "total": totals.get("total")}

        # totals values + invariants on the API response itself
        want_totals = {
            "total": want["total"],
            "ownDone": want["ownDone"],
            "myOverdue": len(want_groups["overdue"]),
            "myOpen": len(want_groups["open"]),
            "taskOverdue": want["overdue"],
            "taskDone": want["done"],
        }
        for k, v in want_totals.items():
            if totals.get(k) != v:
                problems[f"totals.{k}"] = {"api": totals.get(k), "want": v}
        if len(api_groups["overdueOthers"]) + len(api_groups["done"]) != totals.get("ownDone"):
            problems["ownDone_ne_overdueOthers_plus_done"] = {
                "overdueOthers": len(api_groups["overdueOthers"]), "done": len(api_groups["done"]),
                "ownDone": totals.get("ownDone")}
        if len(api_groups["overdue"]) + len(api_groups["open"]) != (totals.get("total") or 0) - (totals.get("ownDone") or 0):
            problems["notDone_ne_myOverdue_plus_myOpen"] = {
                "myOverdue": len(api_groups["overdue"]), "myOpen": len(api_groups["open"]),
                "total-ownDone": (totals.get("total") or 0) - (totals.get("ownDone") or 0)}
        if not (want["ownDone"] + want["ownOverdue"] <= want["total"]):
            problems["invariant_ownDone_plus_ownOverdue_le_total"] = want

        # person bucket fields
        if person.get("ownDone") != want["ownDone"]:
            problems["person.ownDone"] = {"api": person.get("ownDone"), "want": want["ownDone"]}
        if person.get("ownOverdue") != want["ownOverdue"]:
            problems["person.ownOverdue"] = {"api": person.get("ownOverdue"), "want": want["ownOverdue"]}
        if abs((person.get("ownDoneRate") or 0) - want["ownDoneRate"]) > 0.11:
            problems["person.ownDoneRate"] = {"api": person.get("ownDoneRate"), "want": want["ownDoneRate"]}
        if abs((person.get("ownOverdueRate") or 0) - want["ownOverdueRate"]) > 0.11:
            problems["person.ownOverdueRate"] = {"api": person.get("ownOverdueRate"), "want": want["ownOverdueRate"]}

        # overdue / open are sorted by due ascending
        for g in ("overdue", "open"):
            dues = [t.get("due") or 0 for t in extra.get(g) or []]
            if dues != sorted(dues):
                problems[f"{g}_sorted_by_due"] = dues

        endpoint = {
            "id": pid, "name": ids[pid],
            "total": totals.get("total"), "ownDone": totals.get("ownDone"),
            "myOverdue": totals.get("myOverdue"), "myOpen": totals.get("myOpen"),
            "taskOverdue": totals.get("taskOverdue"), "taskDone": totals.get("taskDone"),
            "groups": {g: len(api_groups[g]) for g in FOUR}, "problems": problems,
        }
        report["person_endpoints"].append(endpoint)
        if ids[pid] in spot:
            spot[ids[pid]] = endpoint
        if problems:
            failures.append({"id": pid, "name": ids[pid], "problems": problems})
    check("/api/person four mutually-exclusive groups match independent recalculation for ALL people",
          not failures, failures[:3])

    # Lead-verified numbers for 李南锐 (all time) + ownDone/group identities for the 3 spot people
    lead = http_json("/api/person", {"id": "ou_3b9bfa7b1fa35a3cd11b2543241e0501"}).get("totals") or {}
    check("Lead-verified 李南锐 totals 72/64/7/1/40/63",
          lead.get("total") == 72 and lead.get("ownDone") == 64 and lead.get("myOverdue") == 7 and
          lead.get("myOpen") == 1 and lead.get("taskOverdue") == 40 and lead.get("taskDone") == 63, lead)
    for name in ["李南锐", "何茵雅", "黄韦"]:
        row = spot.get(name)
        problems = {}
        if not row:
            problems["missing"] = True
        else:
            g = row["groups"]
            if g["overdueOthers"] + g["done"] != row["ownDone"]:
                problems["ownDone_ne_overdueOthers_plus_done"] = {"groups": g, "ownDone": row["ownDone"]}
            if g["overdue"] + g["open"] != row["total"] - row["ownDone"]:
                problems["myOverdue_plus_myOpen_ne_total_minus_ownDone"] = {"groups": g, "total": row["total"],
                                                                            "ownDone": row["ownDone"]}
        check(f"spot {name}: ownDone = overdueOthers+done and myOverdue+myOpen = total-ownDone", not problems,
              {"row": row, "problems": problems})

    # ---------- edges ----------
    un = http_json("/api/person", {"id": "unassigned"})
    un_want = recompute.get("unassigned") or {}
    check("unassigned person: totals match", (un.get("totals") or {}).get("total") == un_want.get("total") and
          (un.get("totals") or {}).get("ownDone") == un_want.get("ownDone") and
          (un.get("totals") or {}).get("myOverdue") == un_want.get("ownOverdue"),
          {"api": un.get("totals"), "want": {k: un_want.get(k) for k in ("total", "ownDone", "ownOverdue")}})
    ov_un = http_json("/api/overview", {"person": "unassigned"})
    check("overview unassigned selected row matches person", (ov_un.get("selected") or {}).get("ownDone") == un_want.get("ownDone") and
          (ov_un.get("selected") or {}).get("ownOverdue") == un_want.get("ownOverdue"),
          {"selected": ov_un.get("selected")})
    ov_empty = http_json("/api/overview", {"person": "ou_3b9bfa7b1fa35a3cd11b2543241e0501",
                                           "from": "2026-06-01", "to": "2026-06-30"})
    check("empty window: selected null / people empty", ov_empty.get("selected") is None and
          len(ov_empty.get("people") or []) == 0, {"selected": ov_empty.get("selected"),
                                                   "people": len(ov_empty.get("people") or [])})
    empty_person = http_json("/api/person", {"id": "ou_3b9bfa7b1fa35a3cd11b2543241e0501",
                                             "from": "2026-06-01", "to": "2026-06-30"})
    check("empty window person: zero totals and all four groups empty",
          (empty_person.get("totals") or {}).get("total") == 0 and
          all(empty_person.get(g) == [] for g in ("overdue", "open", "overdueOthers", "done")),
          {"totals": empty_person.get("totals"),
           "groups": {g: empty_person.get(g) for g in ("overdue", "open", "overdueOthers", "done")}})
    target = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"
    from_only = http_json("/api/person", {"id": target, "from": "2026-11-01"})
    from_want = person_bucket(tasks, target, day_start("2026-11-01"), 0)
    check("person single-sided from: totals match independent window",
          (from_only.get("totals") or {}).get("total") == from_want["total"] and
          (from_only.get("totals") or {}).get("myOverdue") == from_want["ownOverdue"],
          {"api": from_only.get("totals"), "want": from_want})
    to_only = http_json("/api/person", {"id": target, "to": "2026-11-30"})
    to_want = person_bucket(tasks, target, 0, day_end("2026-11-30"))
    check("person single-sided to: totals match independent window",
          (to_only.get("totals") or {}).get("total") == to_want["total"] and
          (to_only.get("totals") or {}).get("myOverdue") == to_want["ownOverdue"],
          {"api": to_only.get("totals"), "want": to_want})
    reversed_p = http_json("/api/person", {"id": target, "from": "2026-12-01", "to": "2026-11-01"})
    check("person reversed window: empty", (reversed_p.get("totals") or {}).get("total") == 0, reversed_p.get("totals"))

    # ---------- selected person headline uses own rates ----------
    ov_p = http_json("/api/overview", {"person": target})
    selected = ov_p.get("selected") or {}
    check("overview selected headline carries ownDone/ownOverdue/own rates",
          all(k in selected for k in ("ownDone", "ownOverdue", "ownDoneRate", "ownOverdueRate")) and
          ov_p.get("headline") == selected, selected)

    # ---------- static checks for the D1/D2/D4/D7/D8 follow-up ----------
    import re as _re
    client = (TESTS.parent / "client.js").read_text(encoding="utf-8")
    readme = (TESTS.parent / "README.md").read_text(encoding="utf-8")
    check("no data.todo / totals.todo residual in client",
          "data.todo" not in client and "totals.todo" not in client)
    check("client uses data.open for the four-group drawer", "data.open" in client)
    check("D2: overdue panel sub uses headline (not company)",
          "card.overdueDetail').replace('{todo}', headline.overdueTodo)" in client and
          "company.overdueTodo" not in client)
    check("D4: table headers renamed",
          all(f"'{k}':" in client for k in ("col.taskOverdue", "col.overdueRateSelf", "col.doneRateSelf")))
    check("D4: default sort is ownOverdueRate", "useState({ key: 'ownOverdueRate', dir: -1 })" in client)
    check("D8: table container scrolls horizontally",
          "overflow-x:auto" in client and "min-width:860px" in client)
    check("drawer groups are the four personal groups",
          all(f"Group('drawer.{g}'" in client for g in ("myOverdue", "myOpen", "overdueOthers", "doneByMe")))
    for key in ["drawer.myOpen", "drawer.doneByMe", "col.taskOverdue", "col.overdueRateSelf", "col.doneRateSelf"]:
        check(f"locale key {key} in ZH+EN", client.count(f"'{key}':") >= 2, client.count(f"'{key}':"))
    check("D7: README describes the four personal groups and task-level overdue",
          all(x in readme for x in ("四组", "任务级逾期", "我还没完成（未逾期）", "逾期但我已完成")),
          {"hasFourGroups": "四组" in readme, "hasTaskOverdue": "任务级逾期" in readme})

    # ---------- write report ----------
    errors = [c for c in report["checks"] if not c["ok"]]
    report["summary"] = {"checks": len(report["checks"]), "failures": [c["name"] for c in errors]}
    (TESTS / "_attribution-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ATTRIBUTION checks={len(report['checks'])} failures={len(errors)}")
    print("people_table:", json.dumps(report["people"], ensure_ascii=False))
    print("REPORT:", TESTS / "_attribution-report.json")


if __name__ == "__main__":
    main()
