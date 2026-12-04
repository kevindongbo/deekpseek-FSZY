"""读取环境变量，集中管理配置。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

# 读取同目录下的 .env（不存在就忽略，用系统环境变量）
load_dotenv()


def _get(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _get_int(name: str, default: int) -> int:
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(_get(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    # ---------- 飞书 ----------
    app_id: str
    app_secret: str
    # 机器人自己的 open_id，用于判断群里是否 @ 了它；留空则"任何 @ 都响应"
    bot_open_id: str = ""
    # 群里不 @ 也回复（默认关闭，避免刷屏）
    group_reply_without_mention: bool = False

    # ---------- DeepSeek ----------
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    system_prompt: str = (
        "你是接入飞书的智能助手。回答简洁、准确，默认使用中文。"
        "需要分点时用 Markdown 列表，代码用 ``` 包裹。"
    )
    temperature: float = 0.7
    max_tokens: int = 4096
    # 是否让模型"先思考再回答"。聊天场景默认关闭：更快、更省，也不会出现正文为空
    thinking: bool = False
    # 透传给 DeepSeek 的额外参数，例如 {"thinking": {"type": "enabled"}}
    extra_body: dict = field(default_factory=dict)

    # ---------- 会话 ----------
    max_history: int = 20          # 每个会话保留最近多少轮对话
    reply_chunk_size: int = 3000   # 单条消息最大字数，超出自动分段
    max_tool_steps: int = 6        # 一轮对话里最多串多少次工具调用

    # ---------- 多维表格工具 ----------
    bitable_app_token: str = ""    # 常用表的 app_token，用户没给链接时默认用它
    allow_write: bool = False      # 是否允许改数据（默认只读，先看分析结果再打开）
    max_writes_per_turn: int = 5   # 一轮对话最多改几条，防止模型失控批量改表


def load_config() -> Config:
    extra_raw = _get("DEEPSEEK_EXTRA_BODY")
    extra: dict = {}
    if extra_raw:
        try:
            extra = json.loads(extra_raw)
        except json.JSONDecodeError:
            extra = {}

    return Config(
        app_id=_get("FEISHU_APP_ID"),
        app_secret=_get("FEISHU_APP_SECRET"),
        bot_open_id=_get("FEISHU_BOT_OPEN_ID"),
        group_reply_without_mention=_get("GROUP_REPLY_WITHOUT_MENTION", "0") == "1",
        api_key=_get("DEEPSEEK_API_KEY"),
        base_url=_get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=_get("DEEPSEEK_MODEL", "deepseek-flash"),
        system_prompt=_get("SYSTEM_PROMPT", Config.system_prompt),
        temperature=_get_float("DEEPSEEK_TEMPERATURE", 0.7),
        max_tokens=_get_int("DEEPSEEK_MAX_TOKENS", 4096),
        thinking=_get("DEEPSEEK_THINKING", "0").lower() in ("1", "true", "on", "yes"),
        extra_body=extra,
        max_history=_get_int("MAX_HISTORY", 20),
        reply_chunk_size=_get_int("REPLY_CHUNK_SIZE", 3000),
        max_tool_steps=_get_int("MAX_TOOL_STEPS", 6),
        bitable_app_token=_get("BITABLE_APP_TOKEN"),
        allow_write=_get("BITABLE_WRITE", "0").lower() in ("1", "true", "on", "yes"),
        max_writes_per_turn=_get_int("MAX_WRITES_PER_TURN", 5),
    )
