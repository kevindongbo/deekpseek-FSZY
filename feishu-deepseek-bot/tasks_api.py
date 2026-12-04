"""飞书任务（task v2）读写封装，给机器人工具用。

身份选择：面板做过「个人授权」就用个人令牌（能读你自己的清单），否则用应用身份。
个人令牌和面板共用 D:\\deepseek工作\\feishu-tasks\\.state.json，过期会自动刷新。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error

from feishu_api import BASE, FeishuAPI, FeishuError

STATE_FILE = os.environ.get("FEISHU_TASKS_STATE", r"D:\deepseek工作\feishu-tasks\.state.json")
TZ_OFFSET = 8 * 3600  # 北京时间


class TasksAPI:
    def __init__(self, api: FeishuAPI, state_file: str | None = None):
        self.api = api
        self.state_file = state_file or STATE_FILE
        self._detail_cache: dict[str, tuple[float, dict]] = {}

    # ------------------------------------------------------------ identity
    def _load_state(self) -> dict:
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                return json.load(f) or {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: dict) -> None:
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            tmp = self.state_file + ".bot.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.state_file)
        except OSError:
            pass

    def _refresh(self, state: dict) -> str:
        user = state.get("user") or {}
        refresh_token = user.get("refreshToken")
        if not refresh_token:
            return ""
        resp = self.api._raw(
            "POST",
            "/authen/v2/oauth/token",
            {
                "grant_type": "refresh_token",
                "client_id": self.api.app_id,
                "client_secret": self.api.app_secret,
                "refresh_token": refresh_token,
            },
        )
        if resp.get("code") not in (0, None) or not resp.get("access_token"):
            state.pop("user", None)
            self._save_state(state)
            return ""
        now = time.time() * 1000
        user.update(
            {
                "accessToken": resp["access_token"],
                "refreshToken": resp.get("refresh_token") or refresh_token,
                "accessExpireAt": now + (int(resp.get("expires_in") or 7200) - 120) * 1000,
                "refreshExpireAt": now + int(resp.get("refresh_token_expires_in") or 2592000) * 1000,
            }
        )
        state["user"] = user
        self._save_state(state)
        return user["accessToken"]

    def identity(self) -> tuple[str, str]:
        """返回 (token, mode)，mode 为 'user' 或 'app'。"""
        state = self._load_state()
        user = state.get("user") or {}
        now = time.time() * 1000
        if user.get("accessToken") and user.get("accessExpireAt", 0) > now:
            return user["accessToken"], "user"
        if user.get("refreshToken"):
            token = self._refresh(state)
            if token:
                return token, "user"
        return self.api.token(), "app"

    def _call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
        token, _ = self.identity()
        if params:
            parts = []
            for key, value in params.items():
                if value in (None, ""):
                    continue
                if isinstance(value, bool):
                    value = "true" if value else "false"
                parts.append(f"{key}={value}")
            if parts:
                path += ("&" if "?" in path else "?") + "&".join(parts)
        resp = self.api._raw(method, path, body, token)
        code = resp.get("code")
        if code not in (0, None):
            raise FeishuError(int(code), resp.get("msg", ""), path)
        return resp.get("data") or {}

    # --------------------------------------------------------------- lists
    def lists(self) -> list[dict]:
        out, page_token = [], ""
        for _ in range(20):
            data = self._call(
                "GET",
                "/task/v2/tasklists",
                params={"page_size": 100, "page_token": page_token, "user_id_type": "open_id"},
            )
            out += data.get("items") or []
            page_token = data.get("page_token") or ""
            if not data.get("has_more") or not page_token:
                break
        return out

    def create_list(self, name: str) -> dict:
        return self._call("POST", "/task/v2/tasklists", {"name": name}).get("tasklist") or {}

    def add_members(self, guid: str, open_ids: list[str]) -> dict:
        members = [{"id": oid, "type": "user", "role": "editor"} for oid in open_ids if oid]
        return self._call("POST", f"/task/v2/tasklists/{guid}/add_members", {"members": members})

    # --------------------------------------------------------------- tasks
    def list_tasks(self, tasklist_guid: str = "", completed: bool | None = None) -> list[dict]:
        out, page_token = [], ""
        params = {"page_size": 100, "page_token": page_token, "user_id_type": "open_id", "completed": completed}
        for _ in range(20):
            if tasklist_guid:
                data = self._call("GET", f"/task/v2/tasklists/{tasklist_guid}/tasks", params=params)
            else:
                data = self._call("GET", "/task/v2/tasks", params=params)
            out += data.get("items") or []
            page_token = data.get("page_token") or ""
            if not data.get("has_more") or not page_token:
                break
            params["page_token"] = page_token
        return out

    def detail(self, guid: str, fresh: bool = False) -> dict:
        hit = self._detail_cache.get(guid)
        if hit and not fresh and time.time() - hit[0] < 90:
            return hit[1]
        data = self._call("GET", f"/task/v2/tasks/{guid}", params={"user_id_type": "open_id"})
        task = data.get("task") or {}
        self._detail_cache[guid] = (time.time(), task)
        return task

    def hydrate(self, items: list[dict], limit: int = 200) -> list[dict]:
        out = []
        for item in items[:limit]:
            guid = item.get("guid")
            if not guid:
                continue
            try:
                out.append({**item, **self.detail(guid)})
            except FeishuError:
                out.append(item)
        return out

    def create_task(
        self,
        summary: str,
        description: str = "",
        due_ms: int = 0,
        all_day: bool = True,
        assignees: list[str] | None = None,
        tasklist_guid: str = "",
    ) -> dict:
        body: dict = {"summary": summary}
        if description:
            body["description"] = description
        if due_ms:
            body["due"] = {"timestamp": str(due_ms), "is_all_day": bool(all_day)}
        if assignees:
            body["members"] = [{"id": oid, "type": "user", "role": "assignee"} for oid in assignees if oid]
        if tasklist_guid:
            body["tasklists"] = [{"tasklist_guid": tasklist_guid}]
        data = self._call("POST", "/task/v2/tasks", body, params={"user_id_type": "open_id"})
        task = data.get("task") or {}
        if task.get("guid"):
            self._detail_cache.pop(task["guid"], None)
        return task

    def update_task(self, guid: str, **fields) -> dict:
        current = self.detail(guid, fresh=True)
        task: dict = {}
        updates: list[str] = []
        if fields.get("summary"):
            task["summary"] = fields["summary"]
            updates.append("summary")
        if fields.get("description") is not None:
            task["description"] = fields["description"]
            updates.append("description")
        if fields.get("due_ms") is not None:
            due_ms = int(fields.get("due_ms") or 0)
            task["due"] = (
                {"timestamp": str(due_ms), "is_all_day": bool(fields.get("all_day", True))} if due_ms else {"timestamp": "0"}
            )
            updates.append("due")
        if fields.get("assignees") is not None:
            # task v2 的 PATCH 不接受 members 字段（会整请求报 1770002），
            # 负责人只能走 add_members / remove_members。
            self._sync_members(guid, current, fields["assignees"])
        if fields.get("completed") is not None:
            task["completed_at"] = str(int(time.time() * 1000)) if fields["completed"] else "0"
            updates.append("completed_at")
        if updates:
            self._call(
                "PATCH",
                f"/task/v2/tasks/{guid}",
                {"task": task, "update_fields": updates},
                params={"user_id_type": "open_id"},
            )
        self._detail_cache.pop(guid, None)
        if not updates and fields.get("assignees") is None:
            return current
        return self.detail(guid, fresh=True)

    def _sync_members(self, guid: str, current: dict, target_ids: list[str]) -> None:
        """按差集增删负责人。重复添加已存在的成员飞书会直接报错，所以先算差分。"""
        assignees = [m for m in (current.get("members") or []) if m.get("role") == "assignee"]
        current_ids = {m.get("id") for m in assignees if m.get("id")}
        target = {oid for oid in (target_ids or []) if oid}
        to_add = [oid for oid in target if oid not in current_ids]
        to_remove = [oid for oid in current_ids if oid not in target]
        if to_add:
            self._call(
                "POST",
                f"/task/v2/tasks/{guid}/add_members",
                {"members": [{"id": oid, "type": "user", "role": "assignee"} for oid in to_add]},
                params={"user_id_type": "open_id"},
            )
        if to_remove:
            self._call(
                "POST",
                f"/task/v2/tasks/{guid}/remove_members",
                {"members": [{"id": oid, "type": "user", "role": "assignee"} for oid in to_remove]},
                params={"user_id_type": "open_id"},
            )

    def delete_task(self, guid: str) -> None:
        self._call("DELETE", f"/task/v2/tasks/{guid}")
        self._detail_cache.pop(guid, None)

    # --------------------------------------------------------------- names
    def search_users(self, query: str) -> list[dict]:
        """按姓名搜人（只有个人身份能做；应用身份返回空）。"""
        token, mode = self.identity()
        if mode != "user":
            return []
        try:
            data = self._call("GET", "/search/v1/user", params={"query": query, "page_size": 10})
        except FeishuError:
            return []
        return [
            {"id": u.get("open_id"), "name": u.get("name") or u.get("open_id")}
            for u in (data.get("users") or [])
            if u.get("open_id")
        ]

    def names(self, ids: list[str]) -> dict[str, str]:
        wanted = [i for i in dict.fromkeys(ids) if i and i.startswith("ou_")]
        out: dict[str, str] = {}
        for i in range(0, len(wanted), 50):
            chunk = wanted[i : i + 50]
            try:
                data = self._call(
                    "GET", "/contact/v3/users/batch", params={"user_ids": ",".join(chunk), "user_id_type": "open_id"}
                )
            except FeishuError:
                break
            for item in data.get("items") or []:
                oid = item.get("open_id")
                if oid:
                    out[oid] = item.get("name") or item.get("en_name") or oid
        return out


# ------------------------------------------------------------------ helpers
def to_ms(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def deadline_ms(task: dict) -> int:
    """截止时刻。全天任务在飞书里是按 UTC 零点存的，这里换算成当天 23:59:59（本地）。"""
    due = task.get("due") or {}
    at = to_ms(due.get("timestamp"))
    if not at:
        return 0
    if due.get("is_all_day"):
        import calendar

        d = time.gmtime(at / 1000)
        return (calendar.timegm((d.tm_year, d.tm_mon, d.tm_mday, 23, 59, 59, 0, 0, 0)) - TZ_OFFSET) * 1000
    return at


def due_text(task: dict) -> str:
    """截止日期文本：全天任务取 UTC 日期，其余取本地日期。"""
    due = task.get("due") or {}
    at = to_ms(due.get("timestamp"))
    if not at:
        return ""
    t = time.gmtime(at / 1000) if due.get("is_all_day") else time.gmtime(at / 1000 + TZ_OFFSET)
    return time.strftime("%Y-%m-%d", t)


def normalize(task: dict) -> dict:
    completed_at = to_ms(task.get("completed_at"))
    created_at = to_ms(task.get("created_at"))
    deadline = deadline_ms(task)
    now_ms = int(time.time() * 1000)
    overdue = not completed_at and deadline > 0 and now_ms > deadline
    assignees = [
        {"id": m.get("id"), "type": m.get("type", "user"), "role": m.get("role")}
        for m in (task.get("members") or [])
        if m.get("role") == "assignee"
    ]
    return {
        "guid": task.get("guid", ""),
        "summary": task.get("summary", ""),
        "description": task.get("description", ""),
        "done": bool(completed_at),
        "completedAt": completed_at,
        "createdAt": created_at,
        "deadline": deadline,
        "dueText": due_text(task),
        "dueAllDay": bool((task.get("due") or {}).get("is_all_day")),
        "overdue": overdue,
        "lateDays": round((completed_at - deadline) / 86400000, 1) if completed_at and deadline else 0.0,
        "assignees": assignees,
        "listGuids": [l.get("tasklist_guid") for l in (task.get("tasklists") or []) if l.get("tasklist_guid")],
        "url": task.get("url", ""),
    }


def day_label(ms: int) -> str:
    if not ms:
        return ""
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000 + TZ_OFFSET))


def stats(tasks: list[dict], from_ms: int = 0, to_ms_value: int = 0) -> dict:
    people: dict[str, dict] = {}
    overall = {"total": 0, "done": 0, "onTime": 0, "late": 0, "overdue": 0, "doing": 0}
    for task in tasks:
        anchor = task["completedAt"] or task["createdAt"]
        if from_ms and (not anchor or anchor < from_ms):
            continue
        if to_ms_value and (not anchor or anchor > to_ms_value):
            continue
        overall["total"] += 1
        if task["done"]:
            key = "late" if task["lateDays"] > 0 else "onTime"
            overall["done"] += 1
            overall[key] += 1
        elif task["overdue"]:
            key = "overdue"
            overall["overdue"] += 1
        else:
            key = "doing"
            overall["doing"] += 1

        for person in task["assignees"] or [{"id": "(none)"}]:
            pid = person.get("id") or "(none)"
            row = people.setdefault(
                pid, {"id": pid, "name": pid, "total": 0, "done": 0, "onTime": 0, "late": 0, "overdue": 0, "doing": 0}
            )
            row["total"] += 1
            row[key] += 1
            if task["done"]:
                row["done"] += 1

    rows = sorted(people.values(), key=lambda r: (-r["total"], r["name"]))
    for row in rows:
        row["rate"] = round(row["done"] * 100 / row["total"]) if row["total"] else 0
        row["onTimeRate"] = round(row["onTime"] * 100 / row["done"]) if row["done"] else 0
    overall["rate"] = round(overall["done"] * 100 / overall["total"]) if overall["total"] else 0
    return {"overall": overall, "rows": rows}


def parse_day_ms(text: str, end_of_day: bool = False) -> int:
    """'2026-11-05' -> 北京时间当天 00:00（或 23:59:59）的毫秒时间戳。用于时间范围过滤。"""
    text = (text or "").strip()[:10]
    if not text:
        return 0
    try:
        parts = [int(p) for p in text.split("-")]
        import calendar

        ts = calendar.timegm((parts[0], parts[1], parts[2], 0, 0, 0, 0, 0, 0)) - TZ_OFFSET
        return (ts + (86399 if end_of_day else 0)) * 1000
    except (ValueError, IndexError):
        return 0


def parse_due_ms(text: str, all_day: bool = True) -> int:
    """'2026-11-06' -> 任务截止时间戳。

    飞书把全天任务的 due 归一化成「当天 UTC 零点」，所以这里也按 UTC 零点发；
    非全天任务没有时间输入，统一按当天 18:00（北京）换算。
    """
    text = (text or "").strip()[:10]
    if not text:
        return 0
    try:
        import calendar

        parts = [int(p) for p in text.split("-")]
        if all_day:
            return calendar.timegm((parts[0], parts[1], parts[2], 0, 0, 0, 0, 0, 0)) * 1000
        return calendar.timegm((parts[0], parts[1], parts[2], 10, 0, 0, 0, 0, 0)) * 1000
    except (ValueError, IndexError):
        return 0
