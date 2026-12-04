# 飞书任务（feishu-tasks）

DSH 侧边栏里的飞书任务面板：直接读写飞书任务中心（task v2），不用导出、不用切网页。机器人的任务工具和它共用同一套身份与令牌。

## 能做什么

- **看**：清单列表、任务列表（按状态 / 负责人 / 关键字 / 时间范围筛），每人完成率、按时率、逾期数
- **改**：新建任务、改标题 / 描述 / 截止时间 / 负责人、勾完成 / 重新打开、删除任务
- **管清单**：新建清单、删除清单（清单里的任务一起删）
- **机器人**：飞书里直接说「帮我记个任务，周五前交周报」「我这个月逾期了几条」，走同一套接口

## 身份

| 身份 | 怎么来 | 能看到的范围 |
| --- | --- | --- |
| 应用身份（默认） | `.env` 里的 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` 换 `tenant_access_token` | 应用自己创建的、或被加进成员的清单 |
| 个人身份（可选） | 面板右上角「个人授权」走 OAuth，令牌存在 `.state.json` | 你本人任务中心的全部清单与任务 |

个人授权需要两步后台配置（只需一次）：

1. 开放平台 → 你的应用 → **安全设置 → 重定向 URL**，加：`http://127.0.0.1:61970/plugins/feishu-tasks/api/oauth/callback`
2. **权限管理** 里确认已开通（并发布版本）：`task:task:read`、`task:task:write`、`task:tasklist:read`、`task:tasklist:write`

没配也不会坏：应用身份照样能建清单、建任务、把任务指派给同事（`task/v2` 建任务时带 `members[].role=assignee`，对方任务中心就能看到）。

## 截止时间的坑

飞书会把**全天任务**的 `due` 归一化成「当天 UTC 零点」。所以：

- 写入：全天任务发 `Date.UTC(y,m,d)`；非全天（面板只选日期）按当地 18:00 换算
- 读取：全天任务的截止时间取「该 UTC 日期在本地 23:59:59」，`dueText` 取 UTC 日期
- 统计/逾期都用这个换算后的 deadline 比较

## 凭证与文件

- 凭证读取顺序：环境变量 `FEISHU_APP_ID`/`FEISHU_APP_SECRET` → `FEISHU_TASKS_ENV` 指向的 .env → 默认 `D:\deepseek工作\feishu-deepseek-bot\.env`
- OAuth 令牌：本目录 `.state.json`（`FEISHU_TASKS_STATE` 可改），机器人的 `tasks_api.py` 读同一个文件并自动刷新
- 飞书开放平台域名：`FEISHU_OPEN_BASE` 可覆盖（代理/自建网关时用）
- 调试：`FEISHU_TASKS_DEBUG=1` 时未预期异常会写到本目录 `.error.log`

## 接口

面板走同源 JSON，前缀 `/plugins/feishu-tasks`（**不能带尾斜杠**，否则只能匹配到前缀本身）：

```
GET    /api/health
GET    /api/lists                                 清单列表
POST   /api/list                                  { name } 新建清单
PATCH  /api/list?guid=…                           { name } 改名
DELETE /api/list?guid=…                           删清单（任务一起删）
POST   /api/list/members?guid=…                   { openIds: ["ou_…"] } 加成员
GET    /api/tasks?tasklist=&status=&q=&assignee=&from=&to=&limit=
POST   /api/tasks                                 { summary, description, due, dueAllDay, assignees, tasklistGuid }
GET    /api/task?guid=…
PATCH  /api/task?guid=…                           { summary?, description?, due?, assignees?, completed? }
DELETE /api/task?guid=…
POST   /api/task/complete?guid=…                  { completed: bool }
GET    /api/stats?tasklist=&from=&to=
GET    /api/users?ids=ou_a,ou_b
GET    /api/users?q=姓名                           （仅个人身份可用）
GET    /api/oauth/start | /api/oauth/callback
POST   /api/oauth/logout
```

`status` 取值：`all` / `todo` / `overdue` / `done`。`from`/`to` 用 `YYYY-MM-DD`。

## 机器人工具

`feishu-deepseek-bot` 里的 `tasks_api.py` + `tools.py`：

| 工具 | 作用 |
| --- | --- |
| `feishu_task_lists` | 列清单 |
| `feishu_task_query` | 查任务（`assignee: "me"` = 当前对话的人） |
| `feishu_task_create` | 建任务（不传 assignees 就指派给说话的人；没清单时自动建「AI 助手任务」） |
| `feishu_task_update` | 改标题/描述/截止/负责人/完成 |
| `feishu_task_complete` | 完成或重开 |
| `feishu_task_stats` | 按人统计完成率、按时率、逾期 |

## 文件

| 文件 | 作用 |
| --- | --- |
| `index.js` | Host 半边：飞书 task v2 读写、OAuth、统计、姓名解析 |
| `client.js` | Client 半边：侧边栏入口 + 任务面板 |
| `locale/zh.json`、`locale/en.json` | 面板元信息（插件管理里显示） |
| `icon.svg` | 侧边栏图标 |
| `tests/e2e.mjs` | 端到端自检（会自建并删除清单/任务） |

## 装好后

插件安装后侧边栏会多一个「任务」图标；如果页面没刷新出来，刷新一次 DSH Web 页面即可。
