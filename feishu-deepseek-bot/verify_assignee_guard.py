#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实跑验证「解析不到负责人」保护（guard）：走机器人同一套 ToolRunner.run()。

要验证的点：
1) feishu_task_update 传中文姓名（应用身份解析不到）→ 返回 error「找不到这些负责人」，
   且任务现有负责人 **保持不变**（修复前会被静默清空）。
2) feishu_task_create 指定 assignees 但解析不到 → 返回 error，**不建任务**。
3) guard 不影响正常路径：assignees=['me'] 能加回负责人，assignees=[] 能清空。

用法（必须用 .venv 里的 python）：
    .venv\\Scripts\\python.exe verify_assignee_guard.py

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
MARK = "[验证]负责人guard"
BAD_NAME = "张三不存在"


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
    print("前置清单数：%d" % len(lists_before))
    print("前置任务数：%d" % len(runner.tasks.list_tasks("")))

    failures: list[str] = []

    # 0) 本次验证专用临时清单，避免把测试任务塞进别人并行测试的清单
    head("0. 建临时清单（本次验证专用）")
    our_list = runner.tasks.create_list("验证临时清单-guard-%s" % time.strftime("%H%M%S")) or {}
    our_list_guid = our_list.get("guid") or ""
    print("临时清单：%s %s" % (our_list_guid, our_list.get("name")))
    if not our_list_guid:
        print("!! 临时清单创建失败")
        return 2

    # 1) 建任务（明确 assignee=me）
    head("1. feishu_task_create(assignees=['me'])，拿到基线负责人")
    summary = "%s-%s" % (MARK, time.strftime("%H%M%S"))
    created = jload(
        runner.run(
            "feishu_task_create",
            {"summary": summary, "due": "2026-11-06", "tasklist": our_list_guid, "assignees": ["me"]},
        )
    )
    print(json.dumps(created, ensure_ascii=False)[:700])
    guid = (created.get("task") or {}).get("guid") or ""
    if not guid:
        print("!! 创建失败")
        return 2
    base_ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    print("基线 assignee=%s" % base_ids)
    if base_ids != [USER]:
        failures.append("基线负责人不是李南锐：%s" % base_ids)

    # 2) guard：update 传解析不到的姓名 → 必须 error，且负责人不变
    head("2. feishu_task_update(assignees=['%s']) —— 应 error 且负责人不变" % BAD_NAME)
    guarded = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": [BAD_NAME]}))
    print("工具返回：%s" % json.dumps(guarded, ensure_ascii=False)[:600])
    after_ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    print("调用后 assignee=%s" % after_ids)
    if "找不到这些负责人" not in str(guarded.get("error") or ""):
        failures.append("没有返回「找不到这些负责人」error：%s" % guarded)
    if after_ids != base_ids:
        failures.append("负责人被改动（静默清空回归）：%s -> %s" % (base_ids, after_ids))

    # 3) guard 不影响正常路径：先清空（[] 是合法清空），再加回 me
    head("3. guard 不影响正常路径：assignees=[] 清空 → assignees=['me'] 加回")
    cleared = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": []}))
    cleared_ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    added = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": ["me"]}))
    added_ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    print("清空：%s -> assignee=%s" % (json.dumps(cleared, ensure_ascii=False)[:160], cleared_ids))
    print("加回：%s -> assignee=%s" % (json.dumps(added, ensure_ascii=False)[:160], added_ids))
    if cleared.get("error") or cleared_ids:
        failures.append("合法清空被 guard 误拦：%s %s" % (cleared, cleared_ids))
    if added.get("error") or added_ids != [USER]:
        failures.append("合法加负责人被误拦：%s %s" % (added, added_ids))

    # 4) guard：create 指定解析不到的姓名 → error 且不建任务
    head("4. feishu_task_create(assignees=['%s']) —— 应 error 且不建任务" % BAD_NAME)
    tasks_before_create = len(runner.tasks.list_tasks(our_list_guid))
    bad_create_summary = summary + "-不应创建"
    bad_created = jload(
        runner.run(
            "feishu_task_create",
            {"summary": bad_create_summary, "tasklist": our_list_guid, "assignees": [BAD_NAME]},
        )
    )
    print("工具返回：%s" % json.dumps(bad_created, ensure_ascii=False)[:500])
    tasks_after_create = runner.tasks.list_tasks(our_list_guid)
    print("临时清单任务数：%d -> %d" % (tasks_before_create, len(tasks_after_create)))
    if "找不到这些负责人" not in str(bad_created.get("error") or ""):
        failures.append("create 没有返回「找不到这些负责人」error：%s" % bad_created)
    if any(str(t.get("summary") or "") == bad_create_summary for t in tasks_after_create):
        failures.append("guard 失败：不该创建的任务被创建了")

    # 5) 顺带记录一个边界行为（不判失败）：混合 ['me', 不存在] 会保留能解析的 me
    head("5. 边界（信息性）：assignees=['me','%s']" % BAD_NAME)
    mixed = jload(runner.run("feishu_task_update", {"guid": guid, "assignees": ["me", BAD_NAME]}))
    mixed_ids = assignee_ids(runner.tasks.detail(guid, fresh=True))
    print("工具返回：%s -> assignee=%s" % (json.dumps(mixed, ensure_ascii=False)[:300], mixed_ids))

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

    mine_left = [t for t in runner.tasks.list_tasks("") if str(t.get("summary") or "").startswith("[验证]")]
    external = [
        (i.get("guid"), i.get("name"))
        for i in runner.tasks.lists()
        if i.get("guid") not in before_guids and i.get("guid") != our_list_guid
    ]
    print("按 [验证] 标记复查剩余任务：%d" % len(mine_left))
    if mine_left:
        failures.append("仍有 [验证] 任务残留：%s" % [t.get("summary") for t in mine_left])
    if external:
        print("（提示）期间出现的其他清单 %d 个，非本次创建，未动：%s" % (len(external), external))

    print("\nGUARD_OK=%s" % (not failures))
    for f in failures:
        print("FAIL: %s" % f)
    return 0 if not failures else 3


if __name__ == "__main__":
    sys.exit(main())
