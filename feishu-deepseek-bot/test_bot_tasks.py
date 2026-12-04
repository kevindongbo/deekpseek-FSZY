#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Offline check of the bot's Feishu-task tools: create/query/update/complete/stats/delete."""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config import load_config
from feishu_api import FeishuAPI
from tools import ToolRunner

USER = "ou_3b9bfa7b1fa35a3cd11b2543241e0501"  # 李南锐


def show(label, raw):
    print("\n=== %s ===" % label)
    print(raw[:1200])
    return raw


def main():
    cfg = load_config()
    runner = ToolRunner(cfg, FeishuAPI(cfg.app_id, cfg.app_secret))
    runner.begin_turn({"open_id": USER})

    show("lists", runner.run("feishu_task_lists", {}))

    created = json.loads(runner.run("feishu_task_create", {
        "summary": "机器人工具自测",
        "description": "由 test_bot_tasks.py 创建，测完删除",
        "due": "2026-11-06",
    }))
    guid = (created.get("task") or {}).get("guid")
    print("created guid:", guid, "extra list:", created.get("createdList"))

    show("query me", runner.run("feishu_task_query", {"assignee": "me", "limit": 5})[:800])
    show("complete", runner.run("feishu_task_complete", {"guid": guid, "done": True}))
    show("update", runner.run("feishu_task_update", {"guid": guid, "summary": "机器人工具自测（已改名）"}))
    show("stats", runner.run("feishu_task_stats", {})[:900])

    runner.tasks.delete_task(guid)
    print("\ncleaned up task", guid)

    # 如果自测过程中自动建了清单，这里把它也删掉
    lists = runner.tasks.lists()
    for item in lists:
        if item.get("name") == "AI 助手任务" and item.get("creator", {}).get("id") == cfg.app_id:
            if not runner.tasks.list_tasks(item.get("guid", "")):
                runner.tasks._call("DELETE", "/task/v2/tasklists/%s" % item["guid"])
                print("cleaned up empty list", item["guid"])
            break


if __name__ == "__main__":
    main()
