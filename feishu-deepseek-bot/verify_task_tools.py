#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实跑验证：走机器人同一套 ToolRunner.run() 调 6 个飞书任务工具，最后把测试数据删干净。

用法（必须用 .venv 里的 python）：
    .venv\\Scripts\\python.exe verify_task_tools.py

输出只含任务/清单信息，不打印任何令牌。
"""

from __future__ import annotations

import json
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config import load_config
from feishu_api import FeishuAPI
from tools import ToolRunner

# 已知真人：李南锐
USER = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"
MARK = "[验证]机器人任务工具实跑"
LEFTOVER_MARKS = ("机器人工具自测", "机器人工具自测（已改名）", MARK)


def jload(raw: str) -> dict:
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return {}


def head(title: str) -> None:
    print("\n=== %s ===" % title)


def main() -> int:
    cfg = load_config()
    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    runner = ToolRunner(cfg, api)

    # 和真实对话一致：begin_turn 记录对话人 open_id（'me' 会解析成此人）
    runner.begin_turn({"open_id": USER, "name": "李南锐"})

    _token, mode = runner.tasks.identity()
    print("身份模式：%s（user=个人令牌 / app=应用身份）" % mode)

    head("0. 前置快照")
    lists_before = runner.tasks.lists()
    before_guids = {item.get("guid") for item in lists_before}
    print("清单数：%d -> %s" % (len(lists_before), [(i.get("guid"), i.get("name")) for i in lists_before]))
    all_before = runner.tasks.list_tasks("")
    print("全部任务数（未完成+已完成）：%d" % len(all_before))

    # 顺手清掉之前离线自测可能残留的测试任务（只认测试标记，不碰真人任务）
    cleaned = []
    for task in all_before:
        summary = str(task.get("summary") or "")
        if any(mark in summary for mark in LEFTOVER_MARKS):
            runner.tasks.delete_task(task["guid"])
            cleaned.append((task["guid"], summary))
    if cleaned:
        print("清理历史测试残留：%s" % cleaned)

    # ---------------------------------------------------------------- 工具 1
    head("1. feishu_task_lists")
    raw = runner.run("feishu_task_lists", {})
    print(raw[:600])

    # ---------------------------------------------------------------- 工具 2
    head("2. feishu_task_create（建一条测试任务）")
    summary = "%s-%s" % (MARK, time.strftime("%H%M%S"))
    created = jload(
        runner.run(
            "feishu_task_create",
            {
                "summary": summary,
                "description": "由 verify_task_tools.py 创建，验证完自动删除",
                "due": "2026-11-06",
                "assignees": ["me"],
            },
        )
    )
    task = created.get("task") or {}
    guid = task.get("guid") or ""
    print(json.dumps(created, ensure_ascii=False)[:800])
    if not guid:
        print("!! 创建失败，后续终止")
        return 2

    # ---------------------------------------------------------------- 工具 3
    head("3. feishu_task_query（按关键词查回刚建的任务）")
    queried = jload(runner.run("feishu_task_query", {"assignee": "me", "keyword": MARK, "limit": 10}))
    print(json.dumps(queried, ensure_ascii=False)[:1000])
    row = next((r for r in queried.get("tasks") or [] if r.get("guid") == guid), None)
    print("查回结果：%s" % ("命中" if row else "未命中"))
    if row:
        print("截止日期回读：%r（期望 2026-11-06）" % row.get("due"))

    # ---------------------------------------------------------------- 工具 4
    head("4. feishu_task_update（改名 + 改截止日期到 2026-11-07）")
    updated = jload(
        runner.run(
            "feishu_task_update",
            {"guid": guid, "summary": summary + "（已改名）", "due": "2026-11-07"},
        )
    )
    print(json.dumps(updated, ensure_ascii=False)[:600])
    fresh = runner.tasks.detail(guid, fresh=True)
    print("改名后回读：summary=%r due=%r" % (fresh.get("summary"), (fresh.get("due") or {}).get("timestamp")))

    # ---------------------------------------------------------------- 工具 5
    head("5. feishu_task_complete（标记完成）")
    completed = jload(runner.run("feishu_task_complete", {"guid": guid, "done": True}))
    print(json.dumps(completed, ensure_ascii=False))
    fresh = runner.tasks.detail(guid, fresh=True)
    print("完成状态回读：completed_at=%r" % fresh.get("completed_at"))

    # ---------------------------------------------------------------- 工具 6
    head("6. feishu_task_stats（按人统计）")
    stats = jload(runner.run("feishu_task_stats", {}))
    print(json.dumps(stats, ensure_ascii=False)[:1200])

    # ---------------------------------------------------------------- 清理
    head("7. 清理测试数据")
    runner.tasks.delete_task(guid)
    gone = True
    try:
        runner.tasks.detail(guid, fresh=True)
    except Exception:  # noqa: BLE001
        gone = False  # 查不到 = 删干净了
    print("删除任务 %s：%s" % (guid, "查不到，已删除" if not gone else "!! 仍能查到"))

    after_query = jload(runner.run("feishu_task_query", {"keyword": MARK, "limit": 10}))
    print("按标记复查剩余：%s" % (after_query.get("counts") or {}))

    lists_after = runner.tasks.lists()
    after_guids = {item.get("guid") for item in lists_after}
    created_lists = after_guids - before_guids
    print("清单数：%d（新增 %d）" % (len(lists_after), len(created_lists)))
    for guid_ in list(created_lists):
        name = next((i.get("name") for i in lists_after if i.get("guid") == guid_), "")
        if name == "AI 助手任务" and not runner.tasks.list_tasks(guid_):
            runner.tasks._call("DELETE", "/task/v2/tasklists/%s" % guid_)
            print("删除本次自动创建的清单：%s %s" % (guid_, name))

    final_lists = runner.tasks.lists()
    final_guids = {item.get("guid") for item in final_lists}
    leftovers = [g for g in created_lists if g in final_guids]
    ok = (not gone) and (not leftovers) and not (
        jload(runner.run("feishu_task_query", {"keyword": MARK, "limit": 10})).get("counts", {}).get("all")
    )
    print("\nCLEANUP_OK=%s" % ok)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
