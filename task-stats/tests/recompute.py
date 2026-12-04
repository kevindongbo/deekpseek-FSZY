"""Independent recomputation of the 任务明细 Bitable ledger.

Runs with the bot project's .venv interpreter and cwd = feishu-deepseek-bot so
config.load_dotenv() picks up the same .env the plugin reads. Read-only: it only
calls the Bitable list APIs. Never prints credentials.

Usage:
  cd D:\\deepseek工作\\feishu-deepseek-bot
  .venv\\Scripts\\python.exe D:\\deepseek工作\\task-stats\\tests\\recompute.py [--dump]

`--dump` also writes the raw records to tests/_records.json for inspection.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

BOT = Path(r"D:\deepseek工作\feishu-deepseek-bot")
TESTS = Path(r"D:\deepseek工作\task-stats\tests")
APP_TOKEN = os.environ.get("FEISHU_TASKSTATS_APP_TOKEN") or "FpPXbPlBMaEAFnsCgxecpwUNn1c"
TABLE_ID = os.environ.get("FEISHU_TASKSTATS_TABLE_ID") or "tblruosl6oChmwaP"

sys.path.insert(0, str(BOT))
os.chdir(BOT)  # config.load_dotenv() reads cwd/.env
from config import load_config  # noqa: E402
from feishu_api import FeishuAPI  # noqa: E402

F_STATUS = "任务完成状态"
F_KIND = "是否已逾期"
F_DUE = "截止时间"
F_COMPLETED = "完成时间"
F_CREATED = "创建时间"
F_UPDATED = "更新时间"
F_ID = "任务 ID"
F_TITLE = "任务标题"
F_OWNERS = "负责人"
F_CREATORS = "创建人"


def val_type(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        inner = sorted({type(x).__name__ for x in v})
        return "list[" + ",".join(inner) + "]"
    if isinstance(v, dict):
        return "dict{" + ",".join(sorted(v)[:6]) + "}"
    return type(v).__name__


def ts(value) -> int:
    """Bitable date field -> ms; tolerate str, s, list-of-dict."""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        n = float(value)
        return int(n * 1000) if 0 < n < 1e11 else int(n)
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            return ts(int(s))
        try:
            return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            return 0
    if isinstance(value, list) and value:
        return ts(value[0])
    if isinstance(value, dict):
        return ts(value.get("value") or value.get("timestamp"))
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
        for k in ("text", "name", "value", "link"):
            if isinstance(value.get(k), str):
                return value[k]
        return ""
    return ""


def done_of(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    s = text_of(value).strip().lower()
    return s in ("true", "1", "是", "已完成", "checked")


def owners_of(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if not isinstance(item, dict):
            s = text_of(item)
            if s:
                out.append({"id": "", "name": s})
            continue
        pid = str(item.get("id") or item.get("open_id") or "")
        name = str(item.get("name") or item.get("en_name") or pid or "")
        if name:
            out.append({"id": pid, "name": name})
    return out


def day(ms: int) -> dt.date:
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone(dt.timedelta(hours=8))).date()


def fmt(ms: int) -> str:
    if not ms:
        return ""
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def main() -> None:
    dump = "--dump" in sys.argv
    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    fields = api.list_fields(APP_TOKEN, TABLE_ID)
    records = api.list_records(APP_TOKEN, TABLE_ID, page_size=500, max_records=1000)
    print(f"records={len(records)} fields={len(fields)}")

    if dump:
        TESTS.mkdir(parents=True, exist_ok=True)
        (TESTS / "_records.json").write_text(
            json.dumps({"app_token": APP_TOKEN, "table_id": TABLE_ID, "records": records}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    print("\n== fields ==")
    for f in fields:
        print(f"  {f.get('field_name')!r} type={f.get('type')} ui_type={f.get('ui_type')}")

    print("\n== value types (top 12 fields) ==")
    for f in fields[:12]:
        name = f.get("field_name")
        types = {}
        for r in records:
            v = (r.get("fields") or {}).get(name)
            t = val_type(v)
            types[t] = types.get(t, 0) + 1
        print(f"  {name!r}: {types}")

    print("\n== sample normalized ==")
    for r in records[:3]:
        f = r.get("fields") or {}
        print(json.dumps({
            "record_id": r.get("record_id"),
            "status_raw": repr(f.get(F_STATUS))[:80],
            "status_bool": done_of(f.get(F_STATUS)),
            "kind_raw": repr(f.get(F_KIND))[:80],
            "kind_text": text_of(f.get(F_KIND)),
            "due": ts(f.get(F_DUE)), "due_text": fmt(ts(f.get(F_DUE))),
            "completed": ts(f.get(F_COMPLETED)), "completed_text": fmt(ts(f.get(F_COMPLETED))),
            "created": ts(f.get(F_CREATED)), "created_text": fmt(ts(f.get(F_CREATED))),
            "task_id": text_of(f.get(F_ID))[:40],
            "owners": owners_of(f.get(F_OWNERS)),
        }, ensure_ascii=False))

    kinds = {}
    no_due = 0
    for r in records:
        f = r.get("fields") or {}
        k = text_of(f.get(F_KIND)).strip() or "(empty)"
        kinds[k] = kinds.get(k, 0) + 1
        if not ts(f.get(F_DUE)):
            no_due += 1
    print("\n== 是否已逾期 distribution ==")
    print(json.dumps(kinds, ensure_ascii=False))
    print("no_due_count =", no_due)


if __name__ == "__main__":
    main()
