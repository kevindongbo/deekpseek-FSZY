#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实跑验证「改负责人」修复：走机器人同一套 ToolRunner.run()，负责人变更不再打 PATCH。

背景：task v2 的 PATCH update_fields 不支持 members（1770002 整请求回滚），
tasks_api.update_task 已改为 add_members / remove_members 差集同步。
用法（必须用 .venv 里的 python）：
    .venv\\Scripts\\python.exe verify_assignee_sync.py

输出只含任务/清单/成员信息，不打印任何令牌。
"""

from __future__ import annotations

import json
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config import load_config
from feishu_api import FeishuAPI
from tools import ToolRunner

USER = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"  # 李南锐
MARK = "[验证]负责人同步"


def jload(raw: str) -> dict:
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return {}


def head(title: str) -> None:
    print("\n=== %s ===" % title)


def assignee_ids(task: dict) -> list[str]:
    return [m.get("id") for m in (task.get("members") or []) if m.get("role") == "assignee" and m.get("id")]


def main() -> int:
    cfg = load_config()
    runner = ToolRunner(cfg, FeishuAPI(cfg.app_id, cfg.app_secret))
    runner.begin_turn({"open_id": USER, "name": "李南锐"})

    print("身份模式：%s" % runner.tasks.identity()[1])
    lists_before = runner.tasks.lists()
    before_guids = {i.get("guid") for i in lists_before}
    print("前置清单数：%d %s" % (len(lists_before), [i.get("name") for i in lists_before]))
    print("前置任务数：%d" % len(runner.tasks.list_tasks("")))

    failures: list[str] = []

    # 0) 建一个本次验证专用的临时清单，避免把测试任务塞进别人并行的测试清单
    head("0. 建临时清单（本次验证专用）")
    our_list = runner.tasks.create_list("验证临时清单-%s" % time.strftime("%H%M%S")) or {}
    our_list_guid = our_list.get("guid") or ""
    print("临时清单：%s %s" % (our_list_guid, our_list.get("name")))
    if not our_list_guid:
        print("!! 临时清单创建失败")
        return 2

    # 1) 建任务（工具默认指派给当前对话人；指定进本次临时清单）
    head("1. feishu_task_create（默认 assignee=me，放进临时清单）")
    summary = "%s-%s" % (MARK, time.strftime("%H%M%S"))
    created = jload(
        runner.run(
            "feishu_task_create",
            {"summary": summary, "due": "2026-11-06", "tasklist": our_list_guid},
        )
    )
    print(json.dumps(created, ensure_ascii=False)[:700])
    guid = (created.get("task") or {}).get("guid") or ""
    if not guid:
        print("!! 创建失败")
        return 2
    t = runner.tasks.detail(guid, fresh=True)
    ids = assignee_ids(t)
    print("创建后 assignee=%s" % ids)
    if USER not in ids:
        failures.append("创建后默认负责人不是当前对话人")

    # 2) 清空负责人（remove_members 路径）
    head("2. feishu_task_update(assignees=[]) —— 清空负责人（remove_members）")
    cleared = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": []}))
    print("工具返回：%s" % json.dumps(cleared, ensure_ascii=False)[:400])
    t = runner.tasks.detail(guid, fresh=True)
    ids = assignee_ids(t)
    print("清空后 assignee=%s" % ids)
    if ids:
        failures.append("清空负责人失败，仍为 %s" % ids)
    if cleared.get("error"):
        failures.append("清空负责人报错：%s" % cleared.get("error"))

    # 3) 重新加上负责人（add_members 路径，修复的核心）
    head("3. feishu_task_update(assignees=['me']) —— 重新加负责人（add_members，之前 1770002 的地方）")
    added = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": ["me"]}))
    print("工具返回：%s" % json.dumps(added, ensure_ascii=False)[:400])
    t = runner.tasks.detail(guid, fresh=True)
    ids = assignee_ids(t)
    print("加负责人后 assignee=%s" % ids)
    if USER not in ids:
        failures.append("加负责人失败，assignee=%s" % ids)
    if added.get("error"):
        failures.append("加负责人报错：%s" % added.get("error"))
    if "1770002" in json.dumps(added, ensure_ascii=False):
        failures.append("仍返回 1770002")

    # 4) 负责人 + 标题 + 截止日期 一次改（确认 PATCH 不再带 members，且不整请求回滚）
    head("4. feishu_task_update(assignees=['me'] + summary + due) —— 组合更新不回滚")
    combo = jload(
        runner.run(
            "feishu_task_update",
            {"guid": guid, "summary": summary + "（已改名）", "due": "2026-11-07", "assignees": ["me"]},
        )
    )
    print("工具返回：%s" % json.dumps(combo, ensure_ascii=False)[:400])
    t = runner.tasks.detail(guid, fresh=True)
    print("组合更新后：summary=%r due_ts=%r assignee=%s"
          % (t.get("summary"), (t.get("due") or {}).get("timestamp"), assignee_ids(t)))
    if t.get("summary") != summary + "（已改名）":
        failures.append("组合更新标题没生效")
    if assignee_ids(t) != [USER]:
        failures.append("组合更新后负责人丢了：%s" % assignee_ids(t))

    # 5) 再清空一次，确保 remove_members 对"刚加上的"成员也生效
    head("5. feishu_task_update(assignees=[]) 再清空")
    cleared2 = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": []}))
    print("工具返回：%s" % json.dumps(cleared2, ensure_ascii=False)[:300])
    ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    print("再次清空后 assignee=%s" % ids)
    if ids:
        failures.append("再次清空失败：%s" % ids)

    # 6) 清理
    head("6. 清理测试数据")
    runner.tasks.delete_task(guid)
    gone = True
    try:
        runner.tasks.detail(guid, fresh=True)
    except Exception:  # noqa: BLE001
        gone = False
    print("删除任务 %s：%s" % (guid, "查不到，已删除" if not gone else "!! 仍能查到"))
    if gone:
        failures.append("测试任务没删掉")

    runner.tasks._call("DELETE", "/task/v2/tasklists/%s" % our_list_guid)
    list_gone = our_list_guid not in {i.get("guid") for i in runner.tasks.lists()}
    print("删除临时清单 %s：%s" % (our_list_guid, "已删除" if list_gone else "!! 仍在"))
    if not list_gone:
        failures.append("临时清单没删掉：%s" % our_list_guid)

    # 只按「本脚本自己的标记/清单」判定残留；并行测试产生的清单不算本次数据
    mine_left = [
        t for t in runner.tasks.list_tasks("") if str(t.get("summary") or "").startswith(MARK)
    ]
    external = [
        (i.get("guid"), i.get("name"))
        for i in runner.tasks.lists()
        if i.get("guid") not in before_guids and i.get("guid") != our_list_guid
    ]
    print("按标记复查剩余测试任务：%d" % len(mine_left))
    if mine_left:
        failures.append("仍有测试任务残留：%s" % [t.get("summary") for t in mine_left])
    if external:
        print("（提示）期间出现的其他清单 %d 个，非本次创建，未动：%s" % (len(external), external))

    print("\nASSIGNEE_SYNC_OK=%s" % (not failures))
    for f in failures:
        print("FAIL: %s" % f)
    return 0 if not failures else 3


if __name__ == "__main__":
    sys.exit(main())
