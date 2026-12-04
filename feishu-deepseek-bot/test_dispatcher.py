"""回归测试：拦住「dispatcher 返回 builder 而不是 build()」这类错误。

这类错误编译和导入都发现不了，只在飞书推事件时报 `_do_without_validation`，
表现就是「机器人不理人」。所以这里断言类型 + 处理器注册情况。

    .\\.venv\\Scripts\\python.exe test_dispatcher.py
"""

from __future__ import annotations

import json
import time

from lark_oapi.api.im.v1 import P2ImMessageReceiveV1

from bot import FeishuBot, extract_post_text
from config import Config


class FakeLLM:
    def __init__(self):
        self.calls = []

    def chat(self, sid, text):
        self.calls.append((sid, text))
        return f"收到：{text}"

    def reset(self, sid):
        pass


cfg = Config(app_id="cli_x", app_secret="sec", api_key="sk-x", bot_open_id="ou_bot")
llm = FakeLLM()
bot = FeishuBot(cfg, llm)
handler = bot.dispatcher()

# ---- 1. 必须是 build() 出来的 handler ----
name = type(handler).__name__
assert name == "EventDispatcherHandler", f"dispatcher() 返回了 {name}，说明忘了 .build()"
print("OK  handler 类型正确:", name)

# ---- 2. 接收消息事件必须已注册 ----
registered = list(getattr(handler, "_processorMap", {}).keys())
assert any("im.message.receive_v1" in k for k in registered), f"没注册接收消息事件，已注册: {registered}"
print("OK  已注册事件:", registered)

# ---- 3. 消息处理链路 ----
replies = []
bot._reply = lambda mid, mtype, body, in_thread=False: (replies.append(body), True)[1]
bot._send = lambda cid, mtype, body: True

data = P2ImMessageReceiveV1(
    {
        "schema": "2.0",
        "event": {
            "sender": {"sender_id": {"open_id": "ou_user"}, "sender_type": "user"},
            "message": {
                "message_id": "om_test_1",
                "chat_id": "oc_test",
                "chat_type": "p2p",
                "message_type": "text",
                "content": json.dumps({"text": "你好"}, ensure_ascii=False),
                "mentions": [],
            },
        },
    }
)
bot._on_message(data)
time.sleep(1.0)
assert llm.calls, "事件没走到处理流程"
print("OK  消息进入处理流程:", llm.calls[0][1])
print("OK  已回复:", len(replies), "条")

# ---- 4. 富文本（带链接）必须能解析出链接 ----
post = json.dumps(
    {
        "title": "",
        "content": [
            [
                {"tag": "a", "href": "https://x.feishu.cn/base/ABC123", "text": "链接"},
                {"tag": "text", "text": "改这个表"},
            ]
        ],
    },
    ensure_ascii=False,
)
text = extract_post_text(post)
assert "ABC123" in text and "改这个表" in text, text
print("OK  富文本解析:", text)

print("\n全部通过")
