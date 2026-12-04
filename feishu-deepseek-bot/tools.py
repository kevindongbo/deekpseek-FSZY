"""给 DeepSeek 挂的「工具」：让它能真的读/写飞书多维表格。

写操作默认关闭（BITABLE_WRITE=0），模型只能查、不能改；
打开后每次修改都会打印到日志，并在回复里明确说明改了什么。
"""

from __future__ import annotations

import json
import logging

from analysis import analyze
from config import Config
from feishu_api import FeishuAPI, FeishuError
from tasks_api import TasksAPI, normalize, parse_day_ms, parse_due_ms, stats as task_stats

log = logging.getLogger("tools")

MAX_RESULT_CHARS = 24000  # 单次工具返回上限，避免把上下文撑爆


def build_schemas(cfg: Config) -> list[dict]:
    """OpenAI / DeepSeek 兼容的 function calling 定义。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "list_tables",
                "description": "列出这个多维表格（base）里的所有数据表，用来确定 table_id。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_token": {"type": "string", "description": "多维表格的 app_token，链接里 /base/ 后面那一段"},
                    },
                    "required": ["app_token"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_fields",
                "description": "列出某张表的字段（列名、类型、选项）。动手前先看字段，否则改不进去。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_token": {"type": "string"},
                        "table_id": {"type": "string", "description": "形如 tblXXXX"},
                    },
                    "required": ["app_token", "table_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_records",
                "description": "读取某张表的记录（含 record_id 和所有字段值）。做统计、找超期、找未完成都靠它。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_token": {"type": "string"},
                        "table_id": {"type": "string"},
                        "max_records": {"type": "integer", "description": "最多取多少条，默认 500"},
                        "field_names": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "只取这些字段，能大幅省 token；不传就是全部字段",
                        },
                    },
                    "required": ["app_token", "table_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "analyze_task_completion",
                "description": (
                    "统计任务完成度：谁逾期未完成、谁超期完成、每人负责任务数。"
                    "这是算好的结论，比你自己读 list_records 再数更准。"
                    "表里需要有：任务标题、负责人、任务已完成人员、截止时间、完成时间、任务完成状态。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_token": {"type": "string"},
                        "table_id": {"type": "string"},
                    },
                    "required": ["app_token", "table_id"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_record",
                "description": (
                    "修改一条记录的若干字段。fields 的键必须是真实字段名，值必须符合字段类型"
                    "（日期用毫秒时间戳，人员用 [{id:open_id}]，单选传选项名）。"
                    "只读模式下调用会失败。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_token": {"type": "string"},
                        "table_id": {"type": "string"},
                        "record_id": {"type": "string", "description": "形如 recXXXX"},
                        "fields": {"type": "object", "description": "要改的字段，例如 {\"完成状态\":\"已完成\"}"},
                    },
                    "required": ["app_token", "table_id", "record_id", "fields"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_lists",
                "description": "列出飞书任务清单（任务中心里的清单），拿到 guid 与名称。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_query",
                "description": (
                    "查询飞书任务。要统计、找逾期、看某人任务都用它。"
                    "assignee 用 'me' 表示当前跟机器人说话的人；不传就是全部。"
                    "tasklist 可以传清单名（模糊匹配）或 guid，不传=全部清单。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasklist": {"type": "string", "description": "清单名或 guid，可空"},
                        "status": {
                            "type": "string",
                            "enum": ["all", "todo", "overdue", "done"],
                            "description": "筛选状态，默认 all",
                        },
                        "assignee": {"type": "string", "description": "'me'、open_id 或姓名，可空"},
                        "keyword": {"type": "string", "description": "标题/描述里的关键词，可空"},
                        "from": {"type": "string", "description": "起始日期 YYYY-MM-DD（按完成/创建时间过滤）"},
                        "to": {"type": "string", "description": "截止日期 YYYY-MM-DD"},
                        "limit": {"type": "integer", "description": "最多返回多少条，默认 60"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_create",
                "description": (
                    "新建飞书任务。assignee 不传时指派给当前跟机器人对话的人。"
                    "due 用 'YYYY-MM-DD'；tasklist 传清单名（模糊匹配）或 guid，不传就用第一个清单，"
                    "一个清单都没有时会自动建一个「AI 助手任务」。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string", "description": "任务标题"},
                        "description": {"type": "string", "description": "任务描述，可空"},
                        "due": {"type": "string", "description": "截止日期 YYYY-MM-DD，可空"},
                        "all_day": {"type": "boolean", "description": "是否全天任务，默认 true"},
                        "assignees": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "负责人，'me' / open_id / 姓名；不传=当前对话的人",
                        },
                        "tasklist": {"type": "string", "description": "清单名或 guid，可空"},
                    },
                    "required": ["summary"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_update",
                "description": "改已有任务：标题、描述、截止日期、负责人、完成状态。guid 必须来自查询结果。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "guid": {"type": "string", "description": "任务 guid"},
                        "summary": {"type": "string"},
                        "description": {"type": "string"},
                        "due": {"type": "string", "description": "YYYY-MM-DD；传空字符串表示清掉截止时间"},
                        "all_day": {"type": "boolean"},
                        "assignees": {"type": "array", "items": {"type": "string"}, "description": "'me' / open_id / 姓名"},
                        "completed": {"type": "boolean", "description": "true=标记完成，false=重新打开"},
                    },
                    "required": ["guid"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_complete",
                "description": "把任务标记完成或重新打开。guid 必须来自查询结果。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "guid": {"type": "string"},
                        "done": {"type": "boolean", "description": "默认 true"},
                    },
                    "required": ["guid"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "feishu_task_stats",
                "description": "按人统计任务完成情况：总数、完成、按时、逾期、进行中、完成率。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasklist": {"type": "string", "description": "清单名或 guid，可空"},
                        "from": {"type": "string", "description": "起始日期 YYYY-MM-DD"},
                        "to": {"type": "string", "description": "截止日期 YYYY-MM-DD"},
                    },
                },
            },
        },
    ]


class ToolRunner:
    def __init__(self, cfg: Config, api: FeishuAPI):
        self.cfg = cfg
        self.api = api
        self.tasks = TasksAPI(api)
        self.current_user = {"open_id": "", "name": ""}
        self.schemas = build_schemas(cfg)
        self._writes_this_turn = 0

    def begin_turn(self, user: dict | None = None) -> None:
        """每轮对话开始时重置写入预算，防止模型在一次回答里狂改。"""
        self._writes_this_turn = 0
        if user:
            self.current_user = {"open_id": user.get("open_id", ""), "name": user.get("name", "")}

    # ------------------------------------------------------------ 任务辅助
    def _resolve_ids(self, values) -> list[str]:
        """把 'me' / open_id / 姓名 解析成 open_id 列表。"""
        ids: list[str] = []
        for raw in values or []:
            value = str(raw or "").strip()
            if not value:
                continue
            if value.lower() in ("me", "我", "自己", "本人"):
                if self.current_user.get("open_id"):
                    ids.append(self.current_user["open_id"])
                continue
            if value.startswith("ou_"):
                ids.append(value)
                continue
            for user in self.tasks.search_users(value)[:1]:
                ids.append(user["id"])
        return list(dict.fromkeys(ids))

    def _resolve_tasklist(self, text: str | None) -> tuple[str, list[dict]]:
        lists = self.tasks.lists()
        wanted = (text or "").strip()
        if not wanted:
            return (lists[0].get("guid", "") if lists else ""), lists
        for item in lists:
            if item.get("guid") == wanted:
                return wanted, lists
        low = wanted.lower()
        for item in lists:
            if low in (item.get("name") or "").lower():
                return item.get("guid", ""), lists
        return "", lists

    def _task_rows(self, tasks: list[dict], limit: int) -> list[dict]:
        names = self.tasks.names([a["id"] for task in tasks for a in task["assignees"]])
        rows = []
        for task in tasks[:limit]:
            rows.append(
                {
                    "guid": task["guid"],
                    "summary": task["summary"],
                    "done": task["done"],
                    "overdue": task["overdue"],
                    "due": task.get("dueText", ""),
                    "lateDays": task["lateDays"] if task["done"] else 0,
                    "assignees": [names.get(a["id"], a["id"]) for a in task["assignees"]],
                    "url": task["url"],
                }
            )
        return rows

    # ------------------------------------------------------------------
    def run(self, name: str, args: dict) -> str:
        try:
            if name == "list_tables":
                tables = self.api.list_tables(args["app_token"])
                return _dump([{"table_id": t.get("table_id"), "name": t.get("name")} for t in tables])

            if name == "list_fields":
                fields = self.api.list_fields(args["app_token"], args["table_id"])
                return _dump(
                    [
                        {
                            "field_name": f.get("field_name"),
                            "type": f.get("type"),
                            "property": f.get("property"),
                        }
                        for f in fields
                    ]
                )

            if name == "list_records":
                recs = self.api.list_records(
                    args["app_token"],
                    args["table_id"],
                    max_records=int(args.get("max_records") or 500),
                    field_names=args.get("field_names") or None,
                )
                return _dump([{"record_id": r.get("record_id"), "fields": r.get("fields")} for r in recs])

            if name == "analyze_task_completion":
                recs = self.api.list_records(
                    args["app_token"], args["table_id"], max_records=3000
                )
                return _dump(analyze(recs))

            if name == "update_record":
                if not self.cfg.allow_write:
                    return _dump(
                        {
                            "error": "只读模式",
                            "hint": "当前 BITABLE_WRITE=0，不能改数据。请把要改的清单列给用户，"
                            "让用户确认后在 .env 里设 BITABLE_WRITE=1 再执行。",
                        }
                    )
                fields = args.get("fields") or {}
                if not isinstance(fields, dict) or not fields:
                    return _dump({"error": "fields 必须是非空对象"})
                if self._writes_this_turn >= self.cfg.max_writes_per_turn:
                    return _dump(
                        {
                            "error": f"本轮已改 {self._writes_this_turn} 条，达到上限 "
                            f"{self.cfg.max_writes_per_turn} 条",
                            "hint": "先停下来，把剩余要改的清单告诉用户，让他确认后下一轮继续。",
                        }
                    )
                self._writes_this_turn += 1
                log.warning(
                    "写操作 record=%s fields=%s",
                    args.get("record_id"),
                    json.dumps(fields, ensure_ascii=False),
                )
                data = self.api.update_record(
                    args["app_token"], args["table_id"], args["record_id"], fields
                )
                return _dump({"ok": True, "record": (data or {}).get("record")})

            if name == "feishu_task_lists":
                lists = self.tasks.lists()
                return _dump(
                    [
                        {"guid": item.get("guid"), "name": item.get("name"), "members": len(item.get("members") or [])}
                        for item in lists
                    ]
                )

            if name == "feishu_task_query":
                list_guid, _lists = self._resolve_tasklist(args.get("tasklist"))
                status = args.get("status") or "all"
                completed = True if status == "done" else (False if status in ("todo", "overdue") else None)
                items = self.tasks.list_tasks(list_guid, completed)
                tasks = [normalize(t) for t in self.tasks.hydrate(items, limit=300)]

                if args.get("assignee"):
                    ids = set(self._resolve_ids([args["assignee"]]))
                    if ids:
                        tasks = [t for t in tasks if any(a["id"] in ids for a in t["assignees"])]
                keyword = (args.get("keyword") or "").strip().lower()
                if keyword:
                    tasks = [t for t in tasks if keyword in (t["summary"] + " " + t["description"]).lower()]
                if status == "overdue":
                    tasks = [t for t in tasks if t["overdue"]]
                if status == "todo":
                    tasks = [t for t in tasks if not t["done"]]
                from_ms = parse_day_ms(args.get("from") or "")
                to_ms = parse_day_ms(args.get("to") or "", end_of_day=True)
                if from_ms or to_ms:
                    def in_range(t):
                        anchor = t["completedAt"] or t["createdAt"]
                        if not anchor:
                            return False
                        if from_ms and anchor < from_ms:
                            return False
                        if to_ms and anchor > to_ms:
                            return False
                        return True

                    tasks = [t for t in tasks if in_range(t)]

                tasks.sort(
                    key=lambda t: (
                        t["done"],
                        not t["overdue"],
                        t["deadline"] or 2**62,
                        -t["createdAt"],
                    )
                )
                limit = max(1, min(int(args.get("limit") or 60), 200))
                counts = {
                    "all": len(tasks),
                    "todo": sum(1 for t in tasks if not t["done"]),
                    "overdue": sum(1 for t in tasks if t["overdue"]),
                    "done": sum(1 for t in tasks if t["done"]),
                }
                return _dump({"counts": counts, "tasks": self._task_rows(tasks, limit)})

            if name == "feishu_task_create":
                summary = str(args.get("summary") or "").strip()
                if not summary:
                    return _dump({"error": "summary 不能为空"})
                list_guid, _lists = self._resolve_tasklist(args.get("tasklist"))
                requested = args.get("assignees")
                if requested:
                    assignees = self._resolve_ids(requested)
                    if not assignees:
                        return _dump(
                            {
                                "error": "找不到这些负责人：%s" % "、".join(str(v) for v in requested),
                                "hint": "应用身份只能识别 'me' 或 ou_ 开头的 open_id；中文姓名需要先在面板做个人授权才能搜人。",
                            }
                        )
                else:
                    assignees = self._resolve_ids(["me"])
                list_name = ""
                if not list_guid:
                    created = self.tasks.create_list("AI 助手任务")
                    list_guid = created.get("guid", "")
                    list_name = created.get("name", "")
                    if list_guid and self.current_user.get("open_id"):
                        try:
                            self.tasks.add_members(list_guid, [self.current_user["open_id"]])
                        except FeishuError:
                            pass
                task = self.tasks.create_task(
                    summary=summary,
                    description=str(args.get("description") or ""),
                    due_ms=parse_due_ms(args.get("due") or "", bool(args.get("all_day", True))),
                    all_day=bool(args.get("all_day", True)),
                    assignees=assignees,
                    tasklist_guid=list_guid,
                )
                self._writes_this_turn += 1
                log.warning("创建任务 %s assignees=%s", summary, assignees)
                return _dump(
                    {
                        "ok": True,
                        "task": {
                            "guid": task.get("guid"),
                            "summary": task.get("summary"),
                            "due": task.get("due"),
                            "url": task.get("url"),
                        },
                        "createdList": list_name,
                    }
                )

            if name == "feishu_task_update":
                guid = str(args.get("guid") or "").strip()
                if not guid:
                    return _dump({"error": "guid 不能为空"})
                fields: dict = {}
                if args.get("summary"):
                    fields["summary"] = str(args["summary"]).strip()
                if args.get("description") is not None:
                    fields["description"] = str(args["description"])
                if args.get("due") is not None:
                    fields["due_ms"] = parse_due_ms(str(args["due"]), bool(args.get("all_day", True)))
                    fields["all_day"] = bool(args.get("all_day", True))
                if args.get("assignees") is not None:
                    requested = args["assignees"] or []
                    resolved = self._resolve_ids(requested)
                    # 解析不到人时不能往下走：空 assignees 会被理解成「清空负责人」，
                    # 把用户本来有的负责人静默删掉。
                    if requested and not resolved:
                        return _dump(
                            {
                                "error": "找不到这些负责人：%s" % "、".join(str(v) for v in requested),
                                "hint": "没有改动任何字段。应用身份只能识别 'me' 或 ou_ 开头的 open_id；中文姓名需要个人授权。",
                            }
                        )
                    fields["assignees"] = resolved
                if args.get("completed") is not None:
                    fields["completed"] = bool(args["completed"])
                task = self.tasks.update_task(guid, **fields)
                self._writes_this_turn += 1
                return _dump(
                    {
                        "ok": True,
                        "task": {
                            "guid": task.get("guid"),
                            "summary": task.get("summary"),
                            "completed": bool(int(task.get("completed_at") or 0)),
                        },
                    }
                )

            if name == "feishu_task_complete":
                guid = str(args.get("guid") or "").strip()
                if not guid:
                    return _dump({"error": "guid 不能为空"})
                done = bool(args.get("done", True))
                task = self.tasks.update_task(guid, completed=done)
                self._writes_this_turn += 1
                return _dump({"ok": True, "guid": guid, "completed": bool(int(task.get("completed_at") or 0))})

            if name == "feishu_task_stats":
                list_guid, _lists = self._resolve_tasklist(args.get("tasklist"))
                items = self.tasks.list_tasks(list_guid, None)
                tasks = [normalize(t) for t in self.tasks.hydrate(items, limit=300)]
                result = task_stats(
                    tasks,
                    from_ms=parse_day_ms(args.get("from") or ""),
                    to_ms_value=parse_day_ms(args.get("to") or "", end_of_day=True),
                )
                names = self.tasks.names([row["id"] for row in result["rows"]])
                for row in result["rows"]:
                    row["name"] = names.get(row["id"], row["name"])
                return _dump(result)

            return _dump({"error": f"未知工具 {name}"})

        except FeishuError as e:
            hint = ""
            if e.code in (1254030, 1254004, 99991672, 1770002):
                hint = (
                    "；多为应用没有这张表的权限：去表右上角「···」→「添加文档应用」选你的应用并给编辑权限，"
                    "同时在开放平台开 bitable:app"
                )
            return _dump({"error": f"{e.code}: {e.msg}", "hint": hint})
        except Exception as e:  # noqa: BLE001
            log.exception("工具 %s 执行失败", name)
            return _dump({"error": f"{type(e).__name__}: {e}"})


def _dump(obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "…（结果过长已截断）"
    return text
