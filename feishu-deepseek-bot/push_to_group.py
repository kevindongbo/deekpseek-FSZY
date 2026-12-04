"""场景 B：只要"推送到群里"，不需要对话（单向，飞书自定义机器人 Webhook）。

配置：
  飞书群 -> 设置 -> 群机器人 -> 添加机器人 -> 自定义机器人 -> 复制 Webhook 地址
  在 .env 里加：
      FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/xxxx
      FEISHU_WEBHOOK_SECRET=xxxx   # 只有勾了"签名校验"才需要

用法：
    python push_to_group.py "帮我用三句话总结今天的重点"
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import sys
import time

import requests

from config import load_config
from llm import ChatLLM


def gen_sign(secret: str, timestamp: str) -> str:
    """飞书自定义机器人加签：用 'timestamp\\nsecret' 对空串做 HmacSHA256，再 base64。"""
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(string_to_sign.encode("utf-8"), b"", digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def build_card(question: str, answer: str) -> dict:
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "DeepSeek 播报"},
            "template": "blue",
        },
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": f"**问：**{question}"}},
            {"tag": "hr"},
            {"tag": "div", "text": {"tag": "lark_md", "content": answer}},
        ],
    }


def main() -> None:
    load_config()  # 触发 .env 加载（DeepSeek 的 key 从这里读）

    webhook = (os.getenv("FEISHU_WEBHOOK_URL") or "").strip()
    secret = (os.getenv("FEISHU_WEBHOOK_SECRET") or "").strip()
    if not webhook:
        sys.exit("请先在 .env 里设置 FEISHU_WEBHOOK_URL")

    question = " ".join(sys.argv[1:]).strip() or "用一句话介绍 DeepSeek API。"
    answer = ChatLLM(load_config()).chat("webhook", question)

    payload: dict = {"msg_type": "interactive", "card": build_card(question, answer)}
    if secret:
        ts = str(int(time.time()))
        payload["timestamp"] = ts
        payload["sign"] = gen_sign(secret, ts)

    resp = requests.post(webhook, json=payload, timeout=15)
    print(resp.status_code, resp.text)

    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if data.get("code") not in (0, None) or data.get("StatusCode") not in (0, None):
        sys.exit(f"推送失败：{data}")


if __name__ == "__main__":
    main()
