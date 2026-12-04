"""离线自测：不联网、不需要密钥，用假事件 + 假模型跑一遍消息处理链路。

    .\\.venv\\Scripts\\python.exe smoke_test.py

预期：LLM 只被调用 2 次（om_1、om_3）；重复推送、未 @ 的群消息、其他机器人都被过滤。
"""
import time

from lark_oapi.api.im.v1 import P2ImMessageReceiveV1

from bot import FeishuBot, card_of, split_text
from config import Config


class FakeLLM:
    def __init__(self):
        self.sessions = []

    def chat(self, sid, text):
        self.sessions.append((sid, text))
        return f"收到：{text}\n\n" + ("很长的一段话。" * 10)

    def reset(self, sid):
        self.sessions.append((sid, "<reset>"))


def make_event(message_id, chat_type="group", text="@_user_1 你好", mentions=True, sender_type="user"):
    return P2ImMessageReceiveV1(
        {
            "schema": "2.0",
            "event": {
                "sender": {"sender_id": {"open_id": "ou_user"}, "sender_type": sender_type},
                "message": {
                    "message_id": message_id,
                    "chat_id": "oc_1",
                    "chat_type": chat_type,
                    "message_type": "text",
                    "content": '{"text":"%s"}' % text,
                    "mentions": (
                        [{"key": "@_user_1", "id": {"open_id": "ou_bot"}, "name": "bot"}]
                        if mentions
                        else []
                    ),
                },
            },
        }
    )


cfg = Config(
    app_id="cli_x",
    app_secret="sec",
    api_key="sk-x",
    bot_open_id="ou_bot",
    reply_chunk_size=20,
)
llm = FakeLLM()
bot = FeishuBot(cfg, llm)

replies, sends = [], []
bot._reply = lambda mid, mtype, body, in_thread=False: (replies.append((mtype, body)), True)[1]
bot._send = lambda chat_id, mtype, body: (sends.append((mtype, body)), True)[1]

# 1) 群里 @ 机器人 -> 应该处理
bot._on_message(make_event("om_1"))
# 2) 同一条重复推送 -> 应该被去重
bot._on_message(make_event("om_1"))
# 3) 群里没 @ -> 不该处理
bot._on_message(make_event("om_2", mentions=False))
# 4) 单聊 -> 应该处理（即使没有 mentions）
bot._on_message(make_event("om_3", chat_type="p2p", text="你好", mentions=False))
# 5) 别的机器人发的 -> 忽略
bot._on_message(make_event("om_4", sender_type="bot"))

time.sleep(1.0)  # 等后台线程消费

print("LLM 调用:", llm.sessions)
print("回复条数:", len(replies), "后续分段:", len(sends))
print("第一条:", replies[0][0], str(replies[0][1])[:60])
print("---split_text---")
print([len(x) for x in split_text("a" * 45, 20)])
print("---card---")
print(list(card_of("**hi**").keys()))

# ----------------------------------------------------------------------
# 第二部分：DeepSeek 请求/响应用本地假服务器验证（不联网、不需要 key）
# ----------------------------------------------------------------------
import json

import httpx
from openai import OpenAI

from llm import ChatLLM

seen_batches = []


def handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    seen_batches.append(body["messages"])
    return httpx.Response(
        200,
        json={
            "id": "fake",
            "object": "chat.completion",
            "created": 0,
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": f"看到 {len(body['messages'])} 条消息"},
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        },
    )


chat = ChatLLM(cfg)
chat.client = OpenAI(
    api_key="sk-x",
    base_url="https://api.deepseek.com",
    http_client=httpx.Client(transport=httpx.MockTransport(handler)),
)
print("---llm---")
print(chat.chat("s1", "第一句"))
print(chat.chat("s1", "第二句"))
print("两轮上下文条数:", [len(b) for b in seen_batches])
assert [len(b) for b in seen_batches] == [2, 4], "多轮上下文拼接不对"
assert seen_batches[1][1]["content"] == "第一句", "第二轮没带上历史"
print("模型:", [b[0]["role"] for b in seen_batches])

