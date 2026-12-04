"""入口：建长连接，开始收飞书消息。

两种跑法：
    python main.py           前台跑，看日志方便，Ctrl+C 退
    pythonw main.py          后台无窗口跑（计划任务用的就是这个）

日志同时写到 logs\\bot.log（每天切一个，留 7 天）。
"""

from __future__ import annotations

import logging
import os
import sys
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import lark_oapi as lark

from bot import FeishuBot
from config import load_config
from feishu_api import FeishuAPI
from llm import ChatLLM
from tools import ToolRunner

log = logging.getLogger("main")

FMT = logging.Formatter("%(asctime)s %(levelname)-7s %(name)-8s %(message)s")


class _DropNoise(logging.Filter):
    """丢掉无害的 SDK 噪音：没注册处理器的读回执、表情事件等。"""

    NOISE = ("processor not found", "read_v1", "reaction_created_v1", "reaction_deleted_v1")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(n in msg for n in self.NOISE)


def setup_logging() -> Path:
    log_dir = Path(__file__).resolve().parent / "logs"
    log_dir.mkdir(exist_ok=True)
    logfile = log_dir / "bot.log"

    file_handler = TimedRotatingFileHandler(
        logfile, when="midnight", backupCount=7, encoding="utf-8"
    )
    file_handler.setFormatter(FMT)

    console = logging.StreamHandler()
    console.setFormatter(FMT)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)
    root.addHandler(console)

    # 飞书 SDK 有自己的 logger，把它的输出也落到文件里（关掉冒泡，否则会写两遍）
    for name in ("Lark", "lark_oapi"):
        lg = logging.getLogger(name)
        lg.addHandler(file_handler)
        lg.propagate = False
        lg.addFilter(_DropNoise())

    return logfile


def main() -> None:
    logfile = setup_logging()
    log.info("=" * 60)
    log.info("启动，pid=%s，日志：%s", os.getpid(), logfile)

    cfg = load_config()
    missing = [
        name
        for name, value in (
            ("FEISHU_APP_ID", cfg.app_id),
            ("FEISHU_APP_SECRET", cfg.app_secret),
            ("DEEPSEEK_API_KEY", cfg.api_key),
        )
        if not value or "xxxx" in value
    ]
    if missing:
        log.error("缺少环境变量：%s（复制 .env.example 为 .env 并填写）", ", ".join(missing))
        sys.exit(1)

    api = FeishuAPI(cfg.app_id, cfg.app_secret)
    runner = ToolRunner(cfg, api)
    bot = FeishuBot(cfg, ChatLLM(cfg, runner))
    handler = bot.dispatcher()
    # 启动自检：拿到的必须是 build() 后的 handler，否则事件派发会静默失败（机器人"不理人"）
    if type(handler).__name__ != "EventDispatcherHandler":
        log.error("事件处理器构造异常：%s（少了 .build()？）", type(handler).__name__)
        sys.exit(1)

    ws_client = lark.ws.Client(
        cfg.app_id,
        cfg.app_secret,
        event_handler=handler,
        log_level=lark.LogLevel.INFO,
    )

    log.info("模型：%s @ %s（思考：%s）", cfg.model, cfg.base_url, "开" if cfg.thinking else "关")
    log.info(
        "多维表格工具：%s%s",
        "可读可写" if cfg.allow_write else "只读（BITABLE_WRITE=0）",
        f"，默认表 {cfg.bitable_app_token}" if cfg.bitable_app_token else "，默认表未配置",
    )
    task_tools = [
        schema["function"]["name"]
        for schema in runner.schemas
        if schema["function"]["name"].startswith("feishu_task_")
    ]
    log.info("任务工具：%d 个（%s）", len(task_tools), "、".join(task_tools))

    # 断线或异常都不让进程退出，退避重连
    delay = 5
    while True:
        try:
            log.info("正在建立飞书长连接……")
            ws_client.start()          # 内部自带重连；正常返回说明连接被关闭
            log.warning("长连接已关闭，%d 秒后重连", delay)
        except KeyboardInterrupt:
            log.info("收到 Ctrl+C，退出")
            return
        except Exception:              # noqa: BLE001
            log.exception("长连接异常，%d 秒后重试", delay)
        time.sleep(delay)
        delay = min(delay * 2, 120)


if __name__ == "__main__":
    main()
