"""上线前自检：一次把 DeepSeek key、飞书应用凭证、机器人能力、群成员关系全验一遍。

    .\\.venv\\Scripts\\python.exe preflight.py

只读，不会发消息、不会改飞书任何数据。
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

from config import load_config

BASE = "https://open.feishu.cn/open-apis"
OK = "[OK]  "
BAD = "[FAIL]"
WARN = "[WARN]"


def _req(url: str, payload: dict | None = None, token: str | None = None, method: str = "GET"):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, {"raw": body}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)}


def check_env(cfg) -> tuple[bool, bool]:
    """返回 (飞书凭证是否齐, DeepSeek key 是否齐)，缺的跳过而不是直接退出。"""
    print("\n=== 1. 配置 ===")
    feishu_missing, ds_missing = [], []

    if not os.path.exists(".env"):
        print(WARN, ".env 不存在（复制 .env.example 改名）")
    for name, value in (("FEISHU_APP_ID", cfg.app_id), ("FEISHU_APP_SECRET", cfg.app_secret)):
        if not value or "xxxx" in value:
            feishu_missing.append(name)
    if not cfg.api_key or "xxxx" in cfg.api_key:
        ds_missing.append("DEEPSEEK_API_KEY")

    if feishu_missing:
        print(BAD, f"飞书凭证缺：{', '.join(feishu_missing)}")
    else:
        print(OK, f"App ID = {cfg.app_id[:8]}…")
    if ds_missing:
        print(WARN, "DEEPSEEK_API_KEY 没填，本步骤跳过 DeepSeek 检查")
    else:
        print(OK, f"DeepSeek 模型 = {cfg.model}")

    return (not feishu_missing), (not ds_missing)


def check_deepseek(cfg) -> bool:
    print("\n=== 2. DeepSeek API ===")
    t0 = time.time()
    status, body = _req(
        f"{cfg.base_url.rstrip('/')}/chat/completions",
        {
            "model": cfg.model,
            "messages": [{"role": "user", "content": "只回复两个字：可用"}],
            "max_tokens": 32,
            "stream": False,
        },
        token=cfg.api_key,
        method="POST",
    )
    cost = time.time() - t0
    if status != 200:
        print(BAD, f"HTTP {status}: {json.dumps(body, ensure_ascii=False)[:300]}")
        code = (body.get("error") or {}).get("code") or body.get("code")
        if status == 401:
            print("     → key 无效或已删")
        elif status == 402:
            print("     → 余额不足")
        elif status == 404 or "model" in str(code).lower():
            print(f"     → 模型名 '{cfg.model}' 可能不对，试试 deepseek-flash / deepseek-v4-pro")
        return False
    msg = body["choices"][0]["message"]
    usage = body.get("usage", {})
    print(OK, f"{cost:.1f}s  模型 {body.get('model')}  回：{(msg.get('content') or '').strip()[:30]}")
    print(f"      token: 输入 {usage.get('prompt_tokens')} / 输出 {usage.get('completion_tokens')}")
    return True


def check_feishu(cfg) -> bool:
    print("\n=== 3. 飞书 tenant_access_token ===")
    status, body = _req(
        f"{BASE}/auth/v3/tenant_access_token/internal",
        {"app_id": cfg.app_id, "app_secret": cfg.app_secret},
        method="POST",
    )
    if body.get("code") != 0:
        print(BAD, f"HTTP {status} code={body.get('code')} {body.get('msg')}")
        if body.get("code") in (10003, 10014):
            print("     → App ID / Secret 不对，或不是同一个应用")
        return False
    token = body["tenant_access_token"]
    print(OK, f"token 有效期 {body.get('expire')}s")

    print("\n=== 4. 机器人能力 ===")
    status, info = _req(f"{BASE}/bot/v3/info", token=token)
    data = info.get("data") or info
    bot = data.get("bot") or data
    if info.get("code") != 0 or not bot.get("open_id"):
        print(BAD, f"code={info.get('code')} {info.get('msg')}")
        print("     → 应用里没开「机器人」能力，或版本没发布")
        return False
    print(OK, f"机器人 {bot.get('app_name')}  open_id={bot.get('open_id')}")
    if cfg.bot_open_id == bot.get("open_id"):
        print(OK, ".env 里的 FEISHU_BOT_OPEN_ID 已一致（群里只认 @ 它）")
    else:
        print(f"     建议在 .env 里填：FEISHU_BOT_OPEN_ID={bot.get('open_id')}")

    print("\n=== 5. 机器人在哪些会话里 ===")
    status, chats = _req(f"{BASE}/im/v1/chats?page_size=20", token=token)
    if chats.get("code") != 0:
        print(WARN, f"查会话失败 code={chats.get('code')} {chats.get('msg')}")
        print("     → 多半是没开 im:chat:readonly 权限（不影响聊天，只是看不到列表）")
    else:
        items = (chats.get("data") or {}).get("items") or []
        if not items:
            print(WARN, "机器人还不在任何群里 —— 需要把它拉进群，或先在单聊里搜它")
        for c in items:
            print(f"      · {c.get('name')}  ({c.get('chat_id')})")
    return True


def main() -> None:
    cfg = load_config()
    feishu_ok, ds_ok = check_env(cfg)

    results: list[tuple[str, bool]] = []
    if ds_ok:
        results.append(("DeepSeek", check_deepseek(cfg)))
    else:
        results.append(("DeepSeek（未配置，跳过）", False))

    if feishu_ok:
        results.append(("飞书凭证/机器人", check_feishu(cfg)))
    else:
        results.append(("飞书（凭证不全，跳过）", False))

    print("\n=== 汇总 ===")
    for name, ok in results:
        print(f"  {name}: {'通过' if ok else '不通过'}")

    if ds_ok and feishu_ok and all(ok for _, ok in results):
        print("\n可以启动了：.\\\\.venv\\\\Scripts\\\\python.exe main.py")
    else:
        print("\n补齐上面标 FAIL / 跳过 的项再跑一次。")


if __name__ == "__main__":
    main()
