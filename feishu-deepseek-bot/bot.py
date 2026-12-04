"""飞书侧：长连接收消息 -> 丢进队列 -> 调 DeepSeek -> 回复。

要点：
1. 事件回调里只做"解析 + 入队"，立刻返回，避免超过飞书 3 秒回调时限被重推。
2. 用 message_id 去重，飞书在超时/重连时会重复推送同一事件。
3. 单线程队列消费，保证同一会话的上下文顺序，也不会并发打爆 API。
"""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    P2ImMessageReceiveV1,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)

from config import Config
from llm import ChatLLM

log = logging.getLogger("feishu")

MENTION_RE = re.compile(r"@_user_\d+")
RESET_WORDS = {"/reset", "/clear", "/new", "重置", "清空上下文"}


class FeishuBot:
    def __init__(self, cfg: Config, llm: ChatLLM):
        self.cfg = cfg
        self.llm = llm
        self.client = (
            lark.Client.builder()
            .app_id(cfg.app_id)
            .app_secret(cfg.app_secret)
            .log_level(lark.LogLevel.INFO)
            .build()
        )

        # 去重表：message_id -> 收到时间
        self._seen: dict[str, float] = {}
        self._seen_lock = threading.Lock()

        self._jobs: queue.Queue[tuple] = queue.Queue()
        threading.Thread(target=self._worker, name="llm-worker", daemon=True).start()

    # ------------------------------------------------------------------
    # 事件入口
    # ------------------------------------------------------------------
    def dispatcher(self) -> lark.EventDispatcherHandler:
        # 读回执/表情这类事件我们不用；不要给它们注册空处理器
        # （这个 SDK 版本对未注册事件会打印噪音，已由 main.py 的日志过滤器丢掉）
        return (
            lark.EventDispatcherHandler.builder("", "")  # 长连接模式无需 encrypt_key / token
            .register_p2_im_message_receive_v1(self._on_message)
            .build()                                     # 必须 build()，否则派发时报 _do_without_validation
        )

    def _on_message(self, data: P2ImMessageReceiveV1) -> None:
        """飞书 SDK 在独立线程里调用；这里必须快速返回。"""
        try:
            event = data.event
            msg = event.message
            sender = event.sender

            if not msg or not msg.message_id:
                return
            if sender and sender.sender_type == "bot":   # 忽略其他机器人
                return
            if not self._fresh(msg.message_id):          # 重复推送
                return

            chat_type = msg.chat_type or "p2p"
            if chat_type == "group" and not self._is_for_me(msg):
                return

            if msg.message_type == "text":
                text = self._extract_text(msg.content)
            elif msg.message_type == "post":
                text = extract_post_text(msg.content)   # 富文本：带链接/图片的那种
            elif msg.message_type == "merge_forward":
                text = ""
            else:
                self._reply_text(
                    msg.message_id,
                    "目前只支持文本和富文本消息，图片/文件可以先转成文字再发给我～",
                    in_thread=bool(getattr(msg, "thread_id", None)),
                )
                return

            if not text:
                self._reply_text(msg.message_id, "在的，你想问什么？")
                return

            log.info("收到 chat=%s type=%s len=%d", msg.chat_id, chat_type, len(text))
            sender_id = getattr(getattr(sender, "sender_id", None), "open_id", "") or ""
            self._jobs.put(
                (
                    msg.message_id,
                    msg.chat_id,
                    chat_type,
                    bool(getattr(msg, "thread_id", None)),
                    text,
                    {"open_id": sender_id},
                )
            )
        except Exception:
            log.exception("处理飞书事件失败")

    # ------------------------------------------------------------------
    # 后台消费
    # ------------------------------------------------------------------
    def _worker(self) -> None:
        while True:
            message_id, chat_id, chat_type, in_thread, text, user = self._jobs.get()
            try:
                if text.strip().lower() in RESET_WORDS:
                    self.llm.reset(chat_id)
                    self._reply_text(message_id, "已清空这个会话的上下文。", in_thread=in_thread)
                    continue

                answer = self.llm.chat(chat_id, text, user)
                self._push_answer(message_id, chat_id, answer, in_thread, chat_type)
            except Exception as exc:  # noqa: BLE001
                log.exception("调用 DeepSeek 失败")
                self._reply_text(
                    message_id,
                    f"调用模型出错了：{type(exc).__name__}: {exc}",
                    in_thread=in_thread,
                )
            finally:
                self._jobs.task_done()

    def _push_answer(
        self, message_id: str, chat_id: str, answer: str, in_thread: bool, chat_type: str
    ) -> None:
        chunks = split_text(answer, self.cfg.reply_chunk_size)
        for i, chunk in enumerate(chunks):
            if i == 0:
                # 第一条引用用户的问题（群里在话题里也能回到原话题）
                ok = self._reply_markdown(message_id, chunk, in_thread=in_thread)
                if ok:
                    continue
            self._send_markdown(chat_id, chunk)

    # ------------------------------------------------------------------
    # 飞书 API 封装
    # ------------------------------------------------------------------
    def _fresh(self, message_id: str) -> bool:
        now = time.time()
        with self._seen_lock:
            if message_id in self._seen:
                return False
            self._seen[message_id] = now
            if len(self._seen) > 2000:  # 简单清理
                for k, ts in list(self._seen.items()):
                    if now - ts > 3600:
                        self._seen.pop(k, None)
        return True

    def _is_for_me(self, msg) -> bool:
        mentions = getattr(msg, "mentions", None) or []
        if not mentions:
            return self.cfg.group_reply_without_mention
        if self.cfg.bot_open_id:
            for m in mentions:
                open_id = getattr(getattr(m, "id", None), "open_id", None)
                if open_id and open_id == self.cfg.bot_open_id:
                    return True
            return False
        return True  # 没配置 bot_open_id 时，有 @ 就响应

    @staticmethod
    def _extract_text(content: str | None) -> str:
        if not content:
            return ""
        try:
            obj = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return ""
        text = obj.get("text", "") if isinstance(obj, dict) else ""
        return MENTION_RE.sub("", text).strip()

    def _reply_text(self, message_id: str, text: str, in_thread: bool = False) -> bool:
        return self._reply(message_id, "text", {"text": text}, in_thread)

    def _reply_markdown(self, message_id: str, md: str, in_thread: bool = False) -> bool:
        if not self._reply(message_id, "interactive", card_of(md), in_thread):
            return self._reply(message_id, "text", {"text": md}, in_thread)
        return True

    def _reply(self, message_id: str, msg_type: str, body: dict, in_thread: bool) -> bool:
        try:
            builder = ReplyMessageRequestBody.builder().msg_type(msg_type).content(
                json.dumps(body, ensure_ascii=False)
            )
            builder = builder.reply_in_thread(True) if in_thread else builder.reply_in_thread(False)
            req = (
                ReplyMessageRequest.builder()
                .message_id(message_id)
                .request_body(builder.build())
                .build()
            )
            resp = self.client.im.v1.message.reply(req)
            if not resp.success():
                log.error("reply 失败 code=%s msg=%s log_id=%s", resp.code, resp.msg, resp.get_log_id())
                return False
            return True
        except Exception:
            log.exception("reply 异常")
            return False

    def _send_markdown(self, chat_id: str, md: str) -> None:
        if self._send(chat_id, "interactive", card_of(md)):
            return
        self._send(chat_id, "text", {"text": md})

    def _send(self, chat_id: str, msg_type: str, body: dict) -> bool:
        try:
            req = (
                CreateMessageRequest.builder()
                .receive_id_type("chat_id")
                .request_body(
                    CreateMessageRequestBody.builder()
                    .receive_id(chat_id)
                    .msg_type(msg_type)
                    .content(json.dumps(body, ensure_ascii=False))
                    .build()
                )
                .build()
            )
            resp = self.client.im.v1.message.create(req)
            if not resp.success():
                log.error("send 失败 code=%s msg=%s", resp.code, resp.msg)
                return False
            return True
        except Exception:
            log.exception("send 异常")
            return False


# ----------------------------------------------------------------------
def card_of(markdown_text: str) -> dict:
    """把 Markdown 包成飞书消息卡片，比纯文本好看很多。"""
    return {
        "config": {"wide_screen_mode": True, "update_multi": True},
        "elements": [{"tag": "markdown", "content": markdown_text}],
    }


def extract_post_text(content: str | None) -> str:
    """富文本消息 -> 纯文本。链接保留 href（用户常把多维表格链接贴在富文本里）。"""
    if not content:
        return ""
    try:
        obj = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(obj, dict):
        return ""

    title = obj.get("title")
    blocks = obj.get("content")
    if blocks is None:  # 兼容 {"zh_cn": {"title":..., "content":...}}
        for v in obj.values():
            if isinstance(v, dict) and "content" in v:
                title = v.get("title") or title
                blocks = v.get("content")
                break

    parts: list[str] = [str(title)] if title else []
    for row in blocks or []:
        line: list[str] = []
        for el in row if isinstance(row, list) else [row]:
            if not isinstance(el, dict):
                continue
            tag = el.get("tag")
            if tag == "text":
                line.append(el.get("text", ""))
            elif tag == "a":
                line.append(el.get("href") or el.get("text", ""))
            elif tag == "code_block":
                line.append(el.get("text", ""))
            elif tag == "img":
                line.append("[图片]")
            # at：@机器人不带给模型
        if line:
            parts.append("".join(line))
    return "\n".join(parts).strip()


def split_text(text: str, limit: int = 3000) -> list[str]:
    """按段落切分超长回复，避免触发飞书消息长度上限。"""
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else ["（空回复）"]

    chunks: list[str] = []
    buf = ""
    for para in text.split("\n\n"):
        if len(buf) + len(para) + 2 <= limit:
            buf = f"{buf}\n\n{para}" if buf else para
        else:
            if buf:
                chunks.append(buf)
            while len(para) > limit:          # 单段就超长，硬切
                chunks.append(para[:limit])
                para = para[limit:]
            buf = para
    if buf:
        chunks.append(buf)
    return chunks
