# 密钥与权限清单（只有名字，没有值）

所有真实值请填在 `.env`（本机 `feishu-deepseek-bot/.env`，服务器 `/opt/dongbo/app/.env`）。`*` = 必填。

## 环境变量

| 变量 | 用途 | 放在哪 | 获取 |
| --- | --- | --- | --- |
| `FEISHU_APP_ID` * | 飞书自建应用 App ID | 机器人 `.env` / DSH 环境 | 飞书开放平台 → 凭证与基础信息 |
| `FEISHU_APP_SECRET` * | 应用密钥，换 tenant_access_token | 同上 | 同上 |
| `FEISHU_BOT_OPEN_ID` | 机器人自己的 open_id（`ou_` 开头） | 机器人 `.env` | 飞书群里 @ 机器人后从事件里取，或 `preflight.py` 打印 |
| `FEISHU_TASKSTATS_APP_TOKEN` | 任务台账多维表格 app_token | 服务端 `.env` | 多维表格链接 `/base/<app_token>` |
| `FEISHU_TASKSTATS_TABLE_ID` | 任务明细表 table_id | 服务端 `.env` | 表格 URL 里 `?table=` 那段（`tbl` 开头） |
| `BITABLE_APP_TOKEN` | 机器人默认多维表格 | 机器人 `.env` | 同上 |
| `DEEPSEEK_API_KEY` * | DeepSeek API key | 机器人 `.env` | platform.deepseek.com/api_keys |
| `DEEPSEEK_BASE_URL` | 默认 `https://api.deepseek.com` | 机器人 `.env` | — |
| `DEEPSEEK_MODEL` | 默认 `deepseek-flash` | 机器人 `.env` | — |
| `BITABLE_WRITE` | `0` 只读 / `1` 可写 | 机器人 `.env` | — |
| `FEISHU_OPEN_BASE` | 飞书网关域名（代理/自建时覆盖） | DSH 环境 | 默认 `https://open.feishu.cn/open-apis` |
| `FEISHU_TASKS_ENV` | 指向 `.env` 的路径（DSH 插件用） | DSH 环境 | 默认 `D:\deepseek工作\feishu-deepseek-bot\.env` |
| `FEISHU_TASKS_STATE` | 个人 OAuth 令牌文件路径 | DSH 环境 | 默认 `feishu-tasks/.state.json` |
| `FEISHU_TASKSTATS_APP_TOKEN/TABLE_ID` | 见上，任务统计插件专用 | DSH 环境 | 同上 |

## 飞书开放平台权限（自建应用「权限管理」里开通并发布版本）

| 权限 | 用途 |
| --- | --- |
| `task:task:read` / `task:task:write` | 任务读 / 建改完成 |
| `task:tasklist:read` / `task:tasklist:write` | 清单读 / 建删加成员 |
| `contact:user.base:readonly` | 按 open_id 解析姓名 |
| `im:message` / `im:message:send` | 机器人收发消息 |
| `im:chat`（可选） | 群成员相关 |
| `bitable:app` | 多维表格读写 |
| `attendance:attendance:read`（考勤面板用） | 读打卡任务 |

## 个人授权（OAuth，可选）

- 面板「个人授权」走 OAuth，令牌存 `.state.json`
- 回调地址必须登记在：开放平台 → 你的应用 → **安全设置 → 重定向 URL**
  - 本地 DSH：`http://127.0.0.1:<端口>/plugins/feishu-tasks/api/oauth/callback`
  - 部署到服务器后改成你的公网域名对应路径

## 不要提交到仓库

`.env`、`*.log`、`.state.json`、`logs/`、`__pycache__/`、`.venv/`、任何以 `_` 开头的临时文件。
