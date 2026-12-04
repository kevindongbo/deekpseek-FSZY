"""Edge-case checks for the task-stats plugin HTTP surface (read-only).

Usage: .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\edges.py
Writes _edges-report.json next to this file; prints ASCII PASS/FAIL lines.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TESTS = Path(r"D:\deepseek工作\task-stats\tests")
BASE = "http://127.0.0.1:61970/plugins/task-stats"
report: dict = {"checks": [], "data": {}}


def check(name: str, ok: bool, detail="") -> None:
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    if not ok:
        print("FAIL:", name)


def get(path: str, params: dict | None = None) -> tuple[int, dict, dict]:
    url = BASE + path
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body, dict(resp.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            return exc.code, json.loads(raw), {}
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}, {}


def main() -> None:
    # service root + unknown route
    status, body, _ = get("")
    check("service root responds ok", status == 200 and body.get("service") == "task-stats", body)
    status, body, _ = get("/api/nope")
    check("unknown route -> 404 JSON", status == 404 and body.get("ok") is False, {"status": status, "body": body})

    # trailing slashes must still route (dispatcher strips them)
    status, body, _ = get("/api/overview/")
    check("trailing slash routes", status == 200 and body.get("ok") is True, status)

    base = get("/api/overview")[1]
    report["data"]["base_company"] = base.get("company")
    report["data"]["source"] = base.get("source")

    # invalid date strings must not 500. The parser is lenient: non-numeric -> no
    # window, digit-shaped-but-invalid -> JS Date rollover, trailing garbage -> prefix.
    for bad_from, bad_to in [("abc", ""), ("2026-13-99", ""), ("", "abc"), ("2026-11-01x", "2026-11-30y")]:
        status, body, _ = get("/api/overview", {"from": bad_from, "to": bad_to})
        ok = status == 200 and body.get("ok") is True and body.get("error") is None
        report["data"].setdefault("date_parsing", {})[f"{bad_from}|{bad_to}"] = {
            "status": status, "window": body.get("window"),
            "company_total": (body.get("company") or {}).get("total"),
        }
        check(f"invalid date strings tolerated without 500 (from={bad_from!r}, to={bad_to!r})", ok,
              {"status": status, "window": body.get("window")})

    # reversed window -> empty set, still 200
    status, body, _ = get("/api/overview", {"from": "2026-12-01", "to": "2026-11-01"})
    check("reversed window: 200 and zero tasks", status == 200 and body.get("ok") is True and
          (body.get("company") or {}).get("total") == 0, {"status": status, "company": body.get("company")})

    # window boundaries
    status, body, _ = get("/api/overview", {"from": "2026-10-09", "to": "2026-10-09"})
    report["data"]["single_day_2026_10_09"] = body.get("company")
    check("single-day window 2026-10-09 includes that day's tasks",
          (body.get("company") or {}).get("total", 0) >= 1, body.get("company"))

    # cache behaviour: no fresh -> same readAt; fresh=1 -> new readAt
    a = get("/api/overview")[1]
    b = get("/api/overview")[1]
    f = get("/api/overview", {"fresh": "1"})[1]
    ra = (a.get("source") or {}).get("readAt")
    rb = (b.get("source") or {}).get("readAt")
    rf = (f.get("source") or {}).get("readAt")
    report["data"]["cache"] = {"readAt_no_fresh_1": ra, "readAt_no_fresh_2": rb, "readAt_fresh": rf}
    check("60s cache: consecutive non-fresh calls share readAt", ra == rb and ra, {"ra": ra, "rb": rb})
    check("fresh=1 re-reads the Bitable", rf and rf != ra, {"ra": ra, "rf": rf})

    # latency: cached overview vs forced re-read (client passes fresh=1 after the first refresh)
    import time
    t0 = time.perf_counter()
    get("/api/overview")
    cached_ms = round((time.perf_counter() - t0) * 1000, 1)
    t0 = time.perf_counter()
    get("/api/overview", {"fresh": "1"})
    fresh_ms = round((time.perf_counter() - t0) * 1000, 1)
    report["data"]["latency_ms"] = {"cached_overview": cached_ms, "fresh_overview": fresh_ms}
    check("latency probe recorded", cached_ms >= 0 and fresh_ms >= 0, report["data"]["latency_ms"])

    # unassigned pseudo-person: overview exposes the row but /api/person cannot drill it
    people = base.get("people") or []
    unassigned = next((p for p in people if p.get("id") == "unassigned"), None)
    report["data"]["unassigned_row"] = unassigned
    check("people[] contains an unassigned row", bool(unassigned), [p.get("id") for p in people])
    if unassigned:
        ov = get("/api/overview", {"person": "unassigned"})[1]
        pr = get("/api/person", {"id": "unassigned"})[1]
        report["data"]["overview_unassigned"] = {"selected": ov.get("selected"), "headline": ov.get("headline")}
        report["data"]["person_unassigned"] = {"person": pr.get("person"), "totals": pr.get("totals")}
        check("overview person=unassigned selects the 未指派 row",
              (ov.get("selected") or {}).get("id") == "unassigned", ov.get("selected"))
        check("person endpoint for unassigned matches the row (currently 0 -> inconsistency)",
              (pr.get("totals") or {}).get("total") == unassigned.get("total"),
              {"row_total": unassigned.get("total"), "person_totals": pr.get("totals")})

    # person with no tasks in the chosen window -> selected null, headline company
    target = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"
    ov = get("/api/overview", {"person": target, "from": "2027-01-01", "to": "2027-01-31"})[1]
    report["data"]["person_single_day"] = {"selected": ov.get("selected"), "headline": ov.get("headline"),
                                           "company": ov.get("company")}
    check("person outside window: selected null and headline falls back to company",
          ov.get("selected") is None and ov.get("headline") == ov.get("company"),
          {"selected": ov.get("selected")})

    # /api/person edges: from-only / to-only / reversed window / fresh
    for params in [
        {"id": target, "from": "2026-11-01"},
        {"id": target, "to": "2026-11-30"},
        {"id": target, "from": "2026-12-01", "to": "2026-11-01"},
        {"id": target, "fresh": "1"},
        {"id": ""},
    ]:
        status, body, _ = get("/api/person", params)
        check(f"person endpoint edge {params} -> 200 ok", status == 200 and body.get("ok") is True,
              {"status": status, "totals": body.get("totals")})
    reversed_person = get("/api/person", {"id": target, "from": "2026-12-01", "to": "2026-11-01"})[1]
    check("person reversed window -> empty sets", reversed_person.get("totals", {}).get("total") == 0,
          reversed_person.get("totals"))

    # response shape used by the client
    shape_ok = all(k in base for k in ["ok", "source", "window", "company", "headline", "selected", "people", "trend"])
    check("overview response shape", shape_ok, sorted(base.keys()))
    source_ok = all(k in (base.get("source") or {}) for k in ["appToken", "tableId", "tableName", "recordCount", "lastSyncedAt", "readAt"])
    check("overview source shape", source_ok, base.get("source"))
    if base.get("people"):
        p = base["people"][0]
        check("people row shape", all(k in p for k in ["id", "name", "total", "done", "todo", "onTime", "lateDone",
                                                       "overdueTodo", "overdue", "noDue", "doneRate", "overdueRate",
                                                       "onTimeRate"]), sorted(p.keys()))
    if base.get("trend"):
        tr = base["trend"][-1]
        missing = [k for k in ["month", "label", "total", "done", "overdueRate", "doneRate"] if k not in tr]
        check("trend row shape", not missing, {"missing": missing, "row": tr})
    person_rows = get("/api/person", {"id": target})[1]
    if person_rows.get("overdue"):
        item = person_rows["overdue"][0]
        check("person task row shape", all(k in item for k in ["id", "title", "link", "done", "due", "dueText",
                                                               "completed", "completedText", "kind", "overdue",
                                                               "lateDone", "overdueTodo", "daysOverdue", "assignees"]),
              sorted(item.keys()))

    report["summary"] = {"total": len(report["checks"]),
                         "failures": [c["name"] for c in report["checks"] if not c["ok"]]}
    (TESTS / "_edges-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"EDGES checks={len(report['checks'])} failures={len(report['summary']['failures'])}")
    print("REPORT:", TESTS / "_edges-report.json")


if __name__ == "__main__":
    main()
