"""DeepSeek 调用封装：OpenAI 兼容协议 + 多轮上下文 + 工具调用循环。"""

from __future__ import annotations

import json
import logging
import threading
from collections import defaultdict
from datetime import date

from openai import OpenAI

from config import Config

log = logging.getLogger("llm")


class ChatLLM:
    def __init__(self, cfg: Config, tool_runner=None):
        self.cfg = cfg
        self.client = OpenAI(
            api_key=cfg.api_key,
            base_url=cfg.base_url,   # https://api.deepseek.com
            timeout=180.0,
            max_retries=2,
        )
        self.tool_runner = tool_runner
        self._lock = threading.Lock()
        self._history: dict[str, list[dict]] = defaultdict(list)

        # 思考开关：聊天场景默认关掉，省 token 也更快；
        # .env 里 DEEPSEEK_EXTRA_BODY 显式写了 thinking 的话以那边为准。
        extra = dict(cfg.extra_body)
        extra.setdefault("thinking", {"type": "enabled" if cfg.thinking else "disabled"})
        self._extra = extra

    # ------------------------------------------------------------------
    def reset(self, session_id: str) -> None:
        with self._lock:
            self._history.pop(session_id, None)

    def _system_prompt(self) -> str:
        parts = [self.cfg.system_prompt]
        if self.cfg.bitable_app_token:
            parts.append(
                f"\n默认多维表格 app_token：{self.cfg.bitable_app_token}"
                "（用户没给链接时就用这个，不用再问）"
            )
        if self.tool_runner:
            parts.append(
                "\n你可以调用工具读写飞书多维表格和飞书任务。规则："
                "\n1) 动手前先 list_fields 看清字段名和类型，猜字段名会写失败；"
                "\n2) 日期字段用毫秒时间戳，人员字段用 [{\"id\":\"ou_xxx\"}]，单选传选项名；"
                "\n3) 用户要你『改表』时，先用只读工具把结论算清楚，把「要改哪几条、改成什么」列出来；"
                "\n4) 不要编造 record_id，必须来自 list_records 的结果。"
                "\n5) 任务相关：查任务用 feishu_task_query（assignee 传 'me' 就是当前对话的人），"
                "建任务用 feishu_task_create（不传 assignees 就指派给他本人），"
                "改/完成/删除前必须先查到 guid；任务 guid 不要编造。"
                "\n6) 建任务时把用户说的相对时间（明天、周五）换算成 YYYY-MM-DD，今天是 %TODAY%。"
            )
            parts[-1] = parts[-1].replace("%TODAY%", date.today().isoformat())
        return "".join(parts)

    def chat(self, session_id: str, user_text: str, user: dict | None = None) -> str:
        """发送一轮对话，返回助手回复文本（内部可能多次调用模型来跑工具）。"""
        if self.tool_runner:
            self.tool_runner.begin_turn(user)

        with self._lock:
            messages = [{"role": "system", "content": self._system_prompt()}]
            messages.extend(self._history[session_id])
            messages.append({"role": "user", "content": user_text})

        answer = self._run(messages)

        with self._lock:
            h = self._history[session_id]
            h.append({"role": "user", "content": user_text})
            h.append({"role": "assistant", "content": answer})
            keep = max(2, self.cfg.max_history * 2)
            if len(h) > keep:
                del h[: len(h) - keep]
        return answer

    # ------------------------------------------------------------------
    def _create(self, messages: list[dict], with_tools: bool):
        kwargs = dict(
            model=self.cfg.model,
            messages=messages,
            temperature=self.cfg.temperature,
            max_tokens=self.cfg.max_tokens,
            stream=False,
        )
        if self._extra:
            kwargs["extra_body"] = self._extra
        if with_tools and self.tool_runner:
            kwargs["tools"] = self.tool_runner.schemas
            kwargs["tool_choice"] = "auto"
        return self.client.chat.completions.create(**kwargs)

    def _run(self, messages: list[dict]) -> str:
        steps = 0
        while True:
            resp = self._create(messages, with_tools=True)
            choice = resp.choices[0]
            msg = choice.message
            tool_calls = getattr(msg, "tool_calls", None)

            if not tool_calls:
                answer = (msg.content or "").strip()
                if answer:
                    return answer
                if choice.finish_reason == "length":
                    return (
                        "回答被长度限制截断了。把问题拆小一点，或调大 DEEPSEEK_MAX_TOKENS；"
                        "也可以设 DEEPSEEK_THINKING=0 关掉思考。"
                    )
                return "（模型这次没返回内容，再问一次试试）"

            steps += 1
            if steps > self.cfg.max_tool_steps:
                return f"工具调用超过 {self.cfg.max_tool_steps} 轮还没收敛，先停一下。把需求拆小一点再问我。"

            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [tc.model_dump() for tc in tool_calls],
                }
            )
            for tc in tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                log.info("调用工具 %s %s", name, json.dumps(args, ensure_ascii=False)[:200])
                result = self.tool_runner.run(name, args)
                log.info("工具返回 %s 字符", len(result))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
