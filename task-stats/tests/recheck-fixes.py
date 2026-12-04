"""Round-3 recheck for task-stats fixes C1-C6 (read-only).

Focus: C4 (/api/person?id=unassigned), C5 (only the refresh request uses fresh=1,
subsequent person/date requests hit the 60s cache), C6 (person outside the window
falls back to company), and "numbers unchanged vs last round".

Usage: .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\recheck-fixes.py
Writes _recheck-report.json next to this file.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

TESTS = Path(r"D:\deepseek工作\task-stats\tests")
BASE = "http://127.0.0.1:61970/plugins/task-stats"
TARGET = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"  # 李南锐
LAST_ROUND = {
    "all": {"total": 78, "done": 69, "todo": 9, "onTime": 35, "lateDone": 34,
            "overdueTodo": 7, "overdue": 41, "noDue": 23, "overdueRate": 52.6},
    "month": {"total": 10, "done": 3, "todo": 7, "onTime": 3, "lateDone": 0,
              "overdueTodo": 6, "overdue": 6, "noDue": 1, "overdueRate": 60.0},
}
report: dict = {"checks": [], "data": {}}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name)


def call(path, params=None):
    url = BASE + path
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return round((time.perf_counter() - t0) * 1000, 1), body


def main():
    # ---------- numbers unchanged vs last round ----------
    ms0, ov = call("/api/overview")
    _, mo = call("/api/overview", {"from": "2026-11-01", "to": "2026-11-30"})
    report["data"]["company_all"] = ov.get("company")
    report["data"]["company_month"] = mo.get("company")
    report["data"]["records"] = (ov.get("source") or {}).get("recordCount")
    check("record count unchanged (78)", (ov.get("source") or {}).get("recordCount") == 78,
          (ov.get("source") or {}).get("recordCount"))
    for key, want in LAST_ROUND["all"].items():
        check(f"company all {key} unchanged ({want})", (ov.get("company") or {}).get(key) == want,
              {"got": (ov.get("company") or {}).get(key)})
    for key, want in LAST_ROUND["month"].items():
        check(f"company month {key} unchanged ({want})", (mo.get("company") or {}).get(key) == want,
              {"got": (mo.get("company") or {}).get(key)})

    # ---------- C4: unassigned pseudo person ----------
    ms_u, un = call("/api/person", {"id": "unassigned"})
    ov_u = call("/api/overview", {"person": "unassigned"})[1]
    row = (ov_u.get("selected") or {})
    report["data"]["unassigned"] = {"person": un.get("person"), "totals": un.get("totals"),
                                    "overview_row": row,
                                    "done_ids": [t.get("id") for t in un.get("done") or []],
                                    "overdue": un.get("overdue"), "todo": un.get("todo")}
    check("C4 /api/person?id=unassigned total=1", (un.get("totals") or {}).get("total") == 1, un.get("totals"))
    check("C4 unassigned done=1", (un.get("totals") or {}).get("done") == 1, un.get("totals"))
    check("C4 unassigned person row equals overview row",
          all(un["person"].get(k) == row.get(k) for k in
              ["total", "done", "todo", "onTime", "lateDone", "overdueTodo", "overdue", "noDue",
               "doneRate", "overdueRate", "onTimeRate"]),
          {"api": un.get("person"), "overview": row})
    check("C4 overview selected row total=1", row.get("total") == 1, row)

    # ---------- C6: person outside the window ----------
    _, ov_june = call("/api/overview", {"person": TARGET, "from": "2026-06-01", "to": "2026-06-30"})
    report["data"]["c6_june"] = {"selected": ov_june.get("selected"), "people": len(ov_june.get("people") or []),
                                 "headline": ov_june.get("headline"), "company": ov_june.get("company")}
    check("C6 empty-window person: selected null", ov_june.get("selected") is None, ov_june.get("selected"))
    check("C6 empty-window: people empty", len(ov_june.get("people") or []) == 0, len(ov_june.get("people") or []))
    check("C6 empty-window: headline falls back to company", ov_june.get("headline") == ov_june.get("company"))

    # find a non-empty window where a known person (who has tasks overall) is absent
    candidates = ["ou_b3aa350f0f22f5afcad7a583c58f3963",  # 徐彤
                  "ou_32d259faed8a5b638907fb053c9f8294",  # 何茵雅
                  TARGET]
    found = None
    for pid in candidates:
        if found:
            break
        for day in range(1, 32):
            frm = f"2026-10-{day:02d}"
            _, part = call("/api/overview", {"person": pid, "from": frm, "to": frm})
            ids = [p.get("id") for p in part.get("people") or []]
            if ids and pid not in ids:
                found = {"person": pid, "from": frm, "to": frm, "selected": part.get("selected"),
                         "people": ids, "headline": part.get("headline"), "company": part.get("company")}
                break
    report["data"]["c6_nonempty_window"] = found
    if found:
        check("C6 non-empty window without that person: selected null", found["selected"] is None, found["selected"])
        check("C6 non-empty window: person absent from people[]", found["person"] not in found["people"], found["people"])
        check("C6 non-empty window: headline == company", found["headline"] == found["company"])
    else:
        check("C6 non-empty window without that person: found a probe window", False, "no such window in 2026-10")

    # ---------- C5: only the refresh request forces fresh=1 ----------
    _, warm = call("/api/overview")                 # ensure cache warm
    r0 = (warm.get("source") or {}).get("readAt")
    ms_fresh, fresh = call("/api/overview", {"fresh": "1"})   # refresh click
    r1 = (fresh.get("source") or {}).get("readAt")
    ms_person, after_person = call("/api/overview", {"person": TARGET})  # switch person (no fresh)
    r2 = (after_person.get("source") or {}).get("readAt")
    ms_date, after_date = call("/api/overview", {"from": "2026-11-01", "to": "2026-11-30"})  # change date
    r3 = (after_date.get("source") or {}).get("readAt")
    report["data"]["c5"] = {
        "latency_ms": {"cached_warm": ms0, "fresh_refresh": ms_fresh, "after_person": ms_person, "after_date": ms_date},
        "readAt": {"warm": r0, "fresh": r1, "after_person": r2, "after_date": r3},
    }
    check("C5 refresh (fresh=1) re-reads the ledger", r1 != r0, {"r0": r0, "r1": r1})
    check("C5 person switch after refresh hits the cache (readAt unchanged)", r2 == r1, {"r1": r1, "r2": r2})
    check("C5 date change after refresh hits the cache (readAt unchanged)", r3 == r1, {"r1": r1, "r3": r3})
    check("C5 cached requests are much faster than fresh refresh",
          ms_person < ms_fresh and ms_date < ms_fresh,
          {"fresh": ms_fresh, "person": ms_person, "date": ms_date})

    # ---------- shape sanity after fixes ----------
    check("overview still exposes all client fields", all(k in ov for k in
          ["ok", "source", "window", "company", "headline", "selected", "people", "trend"]), sorted(ov.keys()))
    check("unassigned person row task list shape", all("id" in t for t in un.get("done") or []),
          [list(t.keys()) for t in (un.get("done") or [])[:1]])

    # ---------- static review of the new client/host fixes ----------
    import re as _re
    client = (TESTS.parent / "client.js").read_text(encoding="utf-8")
    server = (TESTS.parent / "index.js").read_text(encoding="utf-8")

    check("C5 static: fresh= uses the one-shot force flag",
          "fresh=' + (forceRef.current ? '1' : '0')" in client)
    check("C5 static: refresh+retry set the force flag", client.count("forceRef.current = true") >= 2,
          client.count("forceRef.current = true"))
    check("C5 static: force flag reset after the request starts",
          client.count("forceRef.current = false") == 1, client.count("forceRef.current = false"))
    check("C5 static: overview effect deps include tick", "}, [from, to, personId, tick])" in client)
    check("C5 static: useRef declared for the force flag", "forceRef = React.useRef(false)" in client)

    check("C6 static: fallback effect clears an absent selection",
          "}, [data, personId])" in client and "setPersonId('')" in client)
    check("C6 static: alive guards on both fetch effects", client.count("var alive = true") >= 2,
          client.count("var alive = true"))

    check("C2 static: drawer rate uses locale key", "t('drawer.overdueRate')" in client)
    check("C3 static: drawer tag distinguishes due vs no-due",
          "? t('status.doing')" in client and ": t('drawer.noDue')" in client)
    check("C4 static: host handles the unassigned pseudo id", "id === 'unassigned'" in server)
    for key in ["drawer.overdueRate", "status.doing", "unit.monthSuffix"]:
        check(f"locale key {key} in ZH+EN", client.count(f"'{key}':") >= 2, client.count(f"'{key}':"))

    # C1: current composition is slice(5) + suffix; use the real server labels.
    matches = _re.findall(r"'unit\.monthSuffix':\s*'([^']*)'", client)
    zh_suffix = matches[0] if matches else None
    en_suffix = matches[1] if len(matches) > 1 else None
    server_has_trailing_month = "return year + '年' + Number(month) + '月'" in server
    trend_labels = [t.get("label") or "" for t in (ov.get("trend") or [])]
    rendered = []
    for label in trend_labels:
        zh_rendered = label[5:] + (zh_suffix or "")
        en_rendered = label[5:] + (en_suffix or "")
        rendered.append({"serverLabel": label, "zhRendered": zh_rendered, "enRendered": en_rendered,
                         "bug": zh_rendered.endswith("月月") or "月" in en_rendered})
    report["data"]["c1"] = {
        "serverLabelHasTrailingMonth": server_has_trailing_month,
        "zhSuffix": zh_suffix, "enSuffix": en_suffix,
        "rendered": rendered,
    }
    check("C1 trend label: no doubled 月 in zh / no Chinese 月 in EN",
          all(not r["bug"] for r in rendered) and not server_has_trailing_month, report["data"]["c1"])

    errors = [c for c in report["checks"] if not c["ok"]]
    report["summary"] = {"total": len(report["checks"]), "failures": [c["name"] for c in errors]}
    (TESTS / "_recheck-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRECHECK checks={len(report['checks'])} failures={len(errors)}")
    print("REPORT:", TESTS / "_recheck-report.json")


if __name__ == "__main__":
    main()
