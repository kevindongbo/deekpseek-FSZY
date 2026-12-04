# 密钥与权限清单（只有名字，没有值）

所有真实值只放在**本机**的 `.env` 里，**不进仓库**：

| 位置 | 用途 |
| --- | --- |
| `D:\deepseek工作\feishu-deepseek-bot\.env` | 本机唯一的密钥文件（机器人 + 4 个 DSH 插件都读它） |
| `/opt/dongbo/app/.env` | 阿里云 ECS 上的服务端密钥（只给部署用，和本机无关） |

`*` = 必填。

---

## 0. 给 AI / 新接手的人：怎么读本地密钥

> 这一节写给 GPT / 接手的工程师。**先读这节，再看变量表。**

### 0.1 密钥在哪

本机只有一份真实密钥文件：

```
D:\deepseek工作\feishu-deepseek-bot\.env
```

它被 `.gitignore` 排除（`.env`、`.env.*`），**永远不会出现在仓库里**。仓库里只有模板 `feishu-deepseek-bot\.env.example`。

### 0.2 插件怎么找到它（优先级）

以考勤插件（`attendance-board`）为例，`loadCredentials()` 的读取顺序是：

1. **进程环境变量**：`FEISHU_APP_ID` / `FEISHU_APP_SECRET`（优先级最高，适合 CI / 临时覆盖）
2. **`FEISHU_ATTENDANCE_ENV` 指向的 .env**（相对路径按当前工作目录解析）
3. **默认路径**：`D:\deepseek工作\feishu-deepseek-bot\.env`

任务插件（`feishu-tasks`）同理，用的是 `FEISHU_TASKS_ENV`，默认也是同一个 `.env`。

### 0.3 怎么确认密钥存在（不打印值）

```powershell
$env_file = 'D:\deepseek工作\feishu-deepseek-bot\.env'
Test-Path $env_file

# 只列出键名和值的长度，不泄露内容
Get-Content $env_file | Where-Object { $_ -match '^\s*[A-Z_]+\s*=' } | ForEach-Object {
  $parts = $_ -split '=', 2
  '{0} = <{1} chars>' -f $parts[0].Trim(), $parts[1].Trim().Length
}
```

输出应该类似：

```
FEISHU_APP_ID = <20 chars>
FEISHU_APP_SECRET = <32 chars>
BITABLE_APP_TOKEN = <27 chars>
DEEPSEEK_API_KEY = <35 chars>
```

**只判断存在与长度，不要把值 echo 出来**（终端历史、截图、聊天记录都会泄露）。

### 0.4 怎么把密钥给一个本地脚本用（不落盘、不打印）

PowerShell（推荐）：

```powershell
$env_file = 'D:\deepseek工作\feishu-deepseek-bot\.env'
Get-Content $env_file | Where-Object { $_ -match '^\s*[A-Z_]+\s*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  [Environment]::SetEnvironmentVariable($k.Trim(), $v.Trim(), 'Process')
}
# 之后同进程里跑 node / python 就能读到 process.env.FEISHU_APP_ID
```

Node（读 .env 但不打印）：

```js
import fs from 'node:fs'
const file = process.env.FEISHU_ATTENDANCE_ENV || 'D:\\deepseek工作\\feishu-deepseek-bot\\.env'
for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
  const m = /^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$/.exec(line)
  if (m) process.env[m[1]] = m[2].replace(/^["']|["']$/g, '')
}
// 用 process.env.FEISHU_APP_ID，不要 console.log 它
```

Python（机器人项目自带 `config.py`，已处理引号与注释）：

```python
from config import settings   # feishu-deepseek-bot/config.py
```

### 0.5 密钥缺失 / 新建

```powershell
Copy-Item 'D:\deepseek工作\feishu-deepseek-bot\.env.example' 'D:\deepseek工作\feishu-deepseek-bot\.env'
notepad 'D:\deepseek工作\feishu-deepseek-bot\.env'
```

最少填 3 个：`FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`BITABLE_APP_TOKEN`（考勤发布用）。机器人还要 `DEEPSEEK_API_KEY`。

### 0.6 铁律

1. **永远不要把密钥写进代码、README、提交信息、日志、聊天。** 需要展示时只显示前 4 位 + 长度。
2. 测试脚本里 `console.log(process.env)` 是事故，改完删掉。
3. 怀疑泄露 → 飞书开放平台重置 App Secret、DeepSeek 控制台吊销 key，然后更新 `.env`。
4. 换机器：只拷 `.env`（用 U 盘 / 密码管理器），不要走 Git。

---

## 1. 环境变量

| 变量 | 用途 | 放在哪 | 获取 |
| --- | --- | --- | --- |
| `FEISHU_APP_ID` * | 飞书自建应用 App ID | 机器人 `.env` / DSH 环境 | 飞书开放平台 → 凭证与基础信息 |
| `FEISHU_APP_SECRET` * | 应用密钥，换 tenant_access_token | 同上 | 同上 |
| `FEISHU_BOT_OPEN_ID` | 机器人自己的 open_id（`ou_` 开头） | 机器人 `.env` | 飞书群里 @ 机器人后从事件里取，或 `preflight.py` 打印 |
| `FEISHU_TASKSTATS_APP_TOKEN` | 任务台账多维表格 app_token | 服务端 `.env` | 多维表格链接 `/base/<app_token>` |
| `FEISHU_TASKSTATS_TABLE_ID` | 任务明细表 table_id | 服务端 `.env` | 表格 URL 里 `?table=` 那段（`tbl` 开头） |
| `BITABLE_APP_TOKEN` | 机器人默认多维表格；考勤发布目标 base | 机器人 `.env` | 同上 |
| `FEISHU_ATTENDANCE_BITABLE_APP_TOKEN` | 考勤发布专用 base（优先于 `BITABLE_APP_TOKEN`） | DSH 环境 / `.env` | 同上 |
| `DEEPSEEK_API_KEY` * | DeepSeek API key | 机器人 `.env` | platform.deepseek.com/api_keys |
| `DEEPSEEK_BASE_URL` | 默认 `https://api.deepseek.com` | 机器人 `.env` | — |
| `DEEPSEEK_MODEL` | 默认 `deepseek-flash` | 机器人 `.env` | — |
| `BITABLE_WRITE` | `0` 只读 / `1` 可写 | 机器人 `.env` | — |
| `FEISHU_OPEN_BASE` | 飞书网关域名（代理/自建时覆盖） | DSH 环境 | 默认 `https://open.feishu.cn/open-apis` |
| `FEISHU_TASKS_ENV` | 指向 `.env` 的路径（`feishu-tasks` 用） | DSH 环境 | 默认 `D:\deepseek工作\feishu-deepseek-bot\.env` |
| `FEISHU_ATTENDANCE_ENV` | 指向 `.env` 的路径（`attendance-board` 用） | DSH 环境 | 同上 |
| `FEISHU_TASKS_STATE` | 个人 OAuth 令牌文件路径 | DSH 环境 | 默认 `feishu-tasks/.state.json` |

---

## 2. 飞书开放平台权限（开放平台 → 权限管理 → 开通 → **发布版本**）

> 权限改完必须**创建并发布版本**才生效；只勾选不发布，接口照样报无权限。

### 2.1 考勤面板（`attendance-board`）

| 权限 | 用途 |
| --- | --- |
| `attendance:attendance:read` | 读打卡任务（`user_tasks/query`） |
| `attendance:user_approval:read` | 读补卡 / 外出 / 出差 / 加班 / 请假审批 |
| `contact:scope:readonly` | `contact/v3/scopes` 取应用可见范围 |
| `contact:user.base:readonly` | 按 open_id 批量取姓名 |
| `contact:department.base:readonly` | 取部门名 |
| `bitable:app` | 发布到多维表格 |

### 2.2 任务面板（`task-stats` / `feishu-tasks`）

| 权限 | 用途 |
| --- | --- |
| `task:task:read` / `task:task:write` | 任务读 / 建改完成 |
| `task:tasklist:read` / `task:tasklist:write` | 清单读 / 建删加成员 |
| `contact:user.base:readonly` | 按 open_id 解析姓名 |
| `bitable:app` | 读写多维表格（任务明细同步表） |

### 2.3 机器人（`feishu-deepseek-bot`）

| 权限 | 用途 |
| --- | --- |
| `im:message` / `im:message:send` | 收发消息 |
| `im:chat`（可选） | 群成员相关 |
| `task:*` / `bitable:app` | 工具调用的任务与表格能力 |

### 2.4 权限报错怎么读

飞书返回类似：

```json
{ "code": 99991672, "msg": "Access denied. One of the following scopes is required: [...]" }
```

`msg` 里会列出缺的 scope 名。插件会把 `code` / `logId` / `denied` 原样带回面板，照着补权限 → 发布版本 → 重试即可。

---

## 3. 个人授权（OAuth，可选，仅 `feishu-tasks`）

- 面板「个人授权」走 OAuth，令牌存 `.state.json`（已 gitignore）
- 回调地址必须登记在：开放平台 → 你的应用 → **安全设置 → 重定向 URL**
  - 本地 DSH：`http://127.0.0.1:<端口>/plugins/feishu-tasks/api/oauth/callback`
  - 部署到服务器后改成你的公网域名对应路径
- 端口每次重启 DSH 会变，登记时用当前端口，或改成固定端口

---

## 4. 多维表格文档权限（发布考勤用）

- 应用有 `bitable:app` 只代表「能调接口」，**不代表对某个 base 有权限**
- 如果目标 base 不是应用创建的：打开那张多维表格 → 右上角「…」→ **添加文档应用** → 选中你的应用 → 给「可编辑」
- 给同事看：在多维表格里「分享 / 添加协作者」给可阅读权限，或把表放进团队共享文件夹
- 这两步是**飞书侧人工操作**，插件改不了

---

## 5. 不要提交到仓库

`.env`、`.env.*`（`.env.example` 除外）、`*.log`、`.state.json`、`logs/`、`__pycache__/`、`.venv/`、`node_modules/`、任何以 `_` 开头的临时文件。
