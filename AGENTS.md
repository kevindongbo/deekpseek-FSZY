# AGENTS.md — 给接手这个代码的 AI / 工程师

这份文档让你不看聊天记录也能接手。核心结论先行：**这是跑在 DeepSeek Harness 里的飞书集成，不是独立网站；前端是 DSH 插件的动态模块，后端是插件里的 Node 路由，数据源是飞书多维表格的「任务明细」同步表。**

## 0. 30 秒上手（给 AI 的阅读顺序）

1. 读本文件，知道有 4 个项目、各自形态。
2. 要动机器人/任务面板 → 直接看第 3~5 节。
3. **要动考勤面板 → 必读 [`attendance-board/ARCHITECTURE.md`](attendance-board/ARCHITECTURE.md)**（数据管线、统计口径、踩坑清单都在里面）。
4. 需要连真实飞书 → 读 [`SECRETS.md`](SECRETS.md) 第 0 节：密钥在本机 `D:\deepseek工作\feishu-deepseek-bot\.env`，**不在仓库里**，文档里给了不打印值的读取方式。
5. 改完按第 6 节跑测试；仓库是**运行副本的镜像**，同步方式见第 10 节。

> 本仓库 = 代码 + 文档，**不含任何密钥**。请不要试图从仓库里找 key，也不要让 AI 打印 key。

## 1. 系统构成

```
飞书开放平台 (任务 task-v2 / 多维表格 bitable / 通讯录 contact / IM)
        │  tenant_access_token（应用身份）或 user_access_token（OAuth 个人身份）
        ▼
┌────────────────────────────────────────────────────────────┐
│ DeepSeek Harness (DSH) 桌面/本机应用                          │
│   ├─ task-stats   插件：统计面板（只读多维表格）               │
│   ├─ feishu-tasks 插件：任务 CRUD + OAuth                     │
│   └─ attendance-board 插件：考勤统计                          │
└────────────────────────────────────────────────────────────┘
        ▲
        └─ 前端：DSH Web GUI（同源 /plugins/<id>/api/* 调用插件路由）

feishu-deepseek-bot（独立 Python 进程，与 DSH 无关）
        │  飞书长连接 WebSocket 收消息
        ▼
     DeepSeek Chat Completions（function calling 工具）
        ├─ 多维表格工具（list_tables/list_fields/list_records/analyze/update_record）
        └─ 任务工具（feishu_task_lists/query/create/update/complete/stats）
```

## 2. 目录与关键文件

- `task-stats/`
  - `index.js`：宿主。读多维表格记录 → 归一化 → 统计 → 暴露 `/plugins/task-stats/api/overview`、`/api/person`
  - `client.js`：面板 UI（KPI、近 7 天柱+折线、公司完成度、按分组、人员排行、逾期未完成明细、个人两份清单、抽屉四组折叠）
  - `tests/`：`truth_agg.py`（独立真值）、`verify-overdue.mjs`（不变量校验）、`attribution.py` 等
- `feishu-tasks/`
  - `index.js`：任务 v2 CRUD + OAuth + 统计 + 姓名解析；路由前缀 `/plugins/feishu-tasks`（**不能带尾斜杠**）
  - `client.js`：清单/任务面板
  - `tests/e2e.mjs`、`tests/regressions.mjs`
- `feishu-deepseek-bot/`
  - `main.py` 入口（长连接）、`bot.py`（事件→队列→回复）、`llm.py`（DeepSeek + 工具循环）、`tools.py`（工具 schema+执行）、`tasks_api.py`（任务 v2 封装）、`feishu_api.py`（bitable/通讯录封装）、`config.py`（读 .env）
  - `verify_*.py`：无副作用自测脚本
- `attendance-board/`
  - `index.js`：宿主。飞书同步（scopes → users → user_tasks → remedies → approvals）+ 多维表格发布，路由 `/plugins/attendance-board/sync|publish`
  - `client.js`：解析（xlsx/csv/同步矩阵）+ 统计（排班/周日/跨天/外出加班/出勤率）+ 面板 UI（概览环形图、每日趋势、可折叠列表格）
  - `ARCHITECTURE.md`：**考勤的完整设计、口径、坑，改之前先读**
  - `tests/check-client.mjs`、`tests/check-host.mjs`

## 3. 数据源（最重要）

**任务数据** = 飞书多维表格 `FpPXbPlBMaEAFnsCgxecpwUNn1c` / 表 `tblruosl6oChmwaP`（`任务明细`）。它是「飞书任务 → 多维表格」的**同步表**：API 只读（写会报 `syncTable can not apply action`），删掉的任务会等下一次同步才消失。

关键字段（`record.fields`）：
- `任务标题` = `{text, link}`；`任务完成状态` bool；`完成时间`/`创建时间`/`截止时间` = 毫秒时间戳
- `负责人`/`任务已完成人员` = `[{id,name}]`
- `任务完成方式` = `会签任务` | `或签任务`
- `自定义分组` = `公司任务` | `部门任务` | `单个成员任务` | 空 —— **这才是飞书界面上的分组**
- `任务类型` = `我负责的/我分配的/我关注的/我创建的/全部任务/已完成` 等视图标记（不是分组，别搞混）
- `是否已逾期` = 公式字段（**不要用**，见第 5 节）

## 4. 两个 API 的契约

### task-stats

```
GET /plugins/task-stats/api/overview?from=YYYY-MM-DD&to=&person=&group=&fresh=1
GET /plugins/task-stats/api/person?id=<open_id|unassigned>&from=&to=&group=
```

`overview` 返回：`source{recordCount,lastSyncedAt}`、`company{total,done,todo,onTime,lateDone,overdueTodo,overdue,noDue, doneRate,onTimeRate,overdueRate,overdueRateDated}`、`headline`（选中人时=该人，否则=公司）、`selected`、`people[]`、`trend[]`、`daily[]`、`groupsSummary[]`、`overdueMissing{tasks,byPerson}`。

`people[]` 每人：`id,name,total,done,ownDone,ownLate,ownBlocked,ownOnTime,ownOverdue,doneRate,ownDoneRate,ownOverdueRate,ownLateRate`。

`person` 返回四象限 `groups{overdueOpen, overdueDone, onTimeOpen, onTimeDone}`。

### feishu-tasks

```
GET    /plugins/feishu-tasks/api/health | api/lists | api/tasks | api/stats | api/users
POST   api/list | api/tasks | api/task/complete | api/list/members | api/oauth/logout
GET/PATCH/DELETE api/task?guid= | api/list?guid=
GET    api/oauth/start | api/oauth/callback
```

## 5. 口径与踩过的坑（务必遵守）

1. **全天任务**：飞书把全天截止存成 **UTC 零点**（北京 08:00）。台账没有 `is_all_day` 字段，用「截止时间戳 % 86400000 == 0」识别全天，截止时刻取**当地时间当天 23:59:59.999**。不要用表里的 `是否已逾期` 公式（它会按 UTC 零点判，把"当天截止、当天完成"误判成逾期）。
2. **个人完成时间拿不到**：飞书只记录「谁勾了」（`任务已完成人员`）+「任务整体完成时间」，没有每人勾的时点。所以：
   - 个人逾期 = 任务逾期 **且** 本人未勾完成（`ownOverdue`）
   - 任务整体逾期但本人已勾 = `ownLate`/`ownBlocked`，**只展示、不计个人逾期率**
   - 个人逾期率 = `ownOverdue / total`
3. **会签 vs 或签**：会签全员勾完成才算完（`任务已完成人员` 精确到人）；或签任一人完成即完成（飞书把全员记为完成人，无法区分谁点的）。
4. **任务 v2 的 PATCH 不接受 `members`**：`update_fields` 里没有 `members`，改负责人必须走 `POST /task/v2/tasks/{guid}/add_members` / `remove_members`，且要按差集增删（重复添加会报错）。
5. **路由**：DSH `webServer.register({kind:'prefix', path})` 的 path **不能带尾斜杠**（带尾斜杠只能匹配自身）。
6. **侧边栏图标**：icon 组件收到的是 `{size, active}` 对象，不是数字——`width` 拿到对象会让 SVG 退回 300×150 的巨图。
7. **鉴权**：应用身份只能看到「应用创建的 / 被加进成员的」清单；读全公司任务 = 靠多维表格同步表（应用是文档应用）。tenant token 无租户管理员特权。

## 6. 如何运行与验收

DSH 插件（本机）：
```bash
node --check task-stats/index.js
# 在 DSH 里：plugin_manager install_bundle D:\deepseek工作\task-stats
# 然后 http://127.0.0.1:<port>/plugins/task-stats/api/overview?from=...&to=...
node task-stats/tests/verify-overdue.mjs http://127.0.0.1:<port>
```

考勤面板（本机，详见 `attendance-board/ARCHITECTURE.md` 第 7 节）：
```powershell
$node = 'C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'
& $node --check attendance-board\client.js
Copy-Item attendance-board\index.js attendance-board\tests\_h.mjs; & $node --check attendance-board\tests\_h.mjs; Remove-Item attendance-board\tests\_h.mjs
& $node attendance-board\tests\check-client.mjs
& $node attendance-board\tests\check-host.mjs

# 改完重载插件（Host/Client 都重新加载，无需重启 DSH）
#   plugin_manager set_plugin enable=false target=include:attendance-board
#   plugin_manager set_plugin enable=true  target=include:attendance-board

# 真实同步（端口以当前 DSH GUI 为准）
curl.exe -s -X POST -H "Content-Type: application/json" -d '{\"from\":\"2026-11-01\",\"to\":\"2026-11-30\"}' http://127.0.0.1:<port>/plugins/attendance-board/sync
```

机器人（本机）：
```bash
cd feishu-deepseek-bot
copy .env.example .env   # 填三个密钥
.venv\Scripts\python.exe -m py_compile tasks_api.py tools.py llm.py bot.py main.py
.venv\Scripts\python.exe verify_task_tools.py   # 自测（会建/删一条测试任务）
```

真值对账：
```bash
cd feishu-deepseek-bot
.venv\Scripts\python.exe D:\...\task-stats\tests\truth_agg.py --from 2026-11-01 --to 2026-11-30
# 与 /plugins/task-stats/api/overview 逐字段比对
```

## 7. 部署到网站（阿里云 ECS）

不用把 DSH 部署上服务器。目标是把 `task-stats` 做成 ERP 的一个页面：

- 后端：Django（`codex` 仓库）加 `/api/task-stats/overview|person/`，读飞书多维表格，`IsAuthenticated`
- 前端：`tasks.html` + 原生 JS，Caddy 挂到 `/srv/www`，`https://<域名>/tasks.html`
- 密钥：服务器 `.env`（见 SECRETS.md），走 HTTPS + 登录鉴权
- 部署顺序见 `codex/DEPLOYMENT_ERP_OPERATIONS.md`（备份 → pull → migrate → collectstatic → restart → 验收）

## 8. 已知限制

- 无法算「个人几点完成」，只能算「谁勾了 / 谁没勾」；要精确到人时间必须拆子任务或一人一条任务。
- 同步表只读、删除有延迟；`是否已逾期` 公式不可信（自己按本地日末算）。
- 应用身份看不到个人清单；全公司统计依赖那张同步表的覆盖范围（当前 69/77 条创建人是老板本人，覆盖范围需确认）。
- DSH 的 GUI 是桌面应用，直接公网暴露有风险；对外只暴露 task-stats 的只读页面。

## 9. 接手后的建议顺序

1. 先跑 `truth_agg.py` + `verify-overdue.mjs`，确认数据口径没变。
2. 任何改动先 `node --check` / `python -m py_compile`。
3. 改完跑一遍 `attribution.py`（19 人逐人）与 `regressions.mjs`。
4. 涉及「逾期」的改动，先确认全天任务的 UTC 零点坑有没有被破坏。

## 10. 本地密钥怎么读（AI 必读）

**密钥不在仓库里。** 本机唯一真实密钥文件：

```
D:\deepseek工作\feishu-deepseek-bot\.env
```

插件的读取优先级：进程环境变量 → `FEISHU_ATTENDANCE_ENV` / `FEISHU_TASKS_ENV` 指向的文件 → 上面的默认路径。

安全读取方式（只判断存在与长度，**不打印值**）：

```powershell
$f = 'D:\deepseek工作\feishu-deepseek-bot\.env'
Test-Path $f
Get-Content $f | Where-Object { $_ -match '^\s*[A-Z_]+\s*=' } | ForEach-Object {
  $p = $_ -split '=', 2; '{0} = <{1} chars>' -f $p[0].Trim(), $p[1].Trim().Length
}
```

完整说明（变量清单、权限清单、OAuth、多维表格文档权限、轮换）见 [`SECRETS.md`](SECRETS.md)。

铁律：

- 不要把密钥写进代码 / README / commit / 日志 / 聊天。
- 不要 `console.log(process.env)`。
- 需要贴错误信息时，先把 `Authorization`、`tenant_access_token`、secret 打码。

## 11. 仓库 ↔ 本机运行副本

本机是**运行副本**（DSH 从这里装插件），仓库是**镜像**。改代码要改本机，再同步进仓库：

```powershell
# 本机 → 仓库（新增/更新，不删除仓库里的文档）
robocopy D:\deepseek工作\attendance-board D:\deepseek工作\_push_fszy\attendance-board /E /XD node_modules .git /XF .env .env.* *.log .state.json
robocopy D:\deepseek工作\feishu-tasks       D:\deepseek工作\_push_fszy\feishu-tasks       /E /XD node_modules .git /XF .env .env.* *.log .state.json
robocopy D:\deepseek工作\task-stats         D:\deepseek工作\_push_fszy\task-stats         /E /XD node_modules .git /XF .env .env.* *.log .state.json
robocopy D:\deepseek工作\feishu-deepseek-bot D:\deepseek工作\_push_fszy\feishu-deepseek-bot /E /XD .venv __pycache__ .pytest_cache /XF .env .env.* *.log .state.json
```

也可直接跑 [`tools/sync-from-local.ps1`](tools/sync-from-local.ps1)，然后：

```powershell
# 如果系统禁止运行 .ps1（ExecutionPolicy），用这条
powershell -ExecutionPolicy Bypass -File tools\sync-from-local.ps1
# 或带提交信息一步到位
powershell -ExecutionPolicy Bypass -File tools\sync-from-local.ps1 -Commit "sync: attendance ui"
```

```powershell
cd D:\deepseek工作\_push_fszy
git status
git add -A
git commit -m "sync: ..."
git push
```

> `attendance-board/ARCHITECTURE.md`、本文件、`SECRETS.md`、`PROMPT.md` 只存在于仓库（不会被 robocopy 覆盖，因为 `/E` 不删除目标端多余文件）。
