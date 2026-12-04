# 飞书任务 / 考勤 / 机器人 — DeepSeek Harness 插件集

本仓库收的是跑在 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（DSH）里的飞书集成代码，以及配套的飞书对话机器人。**不含任何真实密钥**——密钥的填写位置和所需权限见 [SECRETS.md](SECRETS.md)。

| 目录 | 作用 | 形态 |
| --- | --- | --- |
| `task-stats/` | 任务统计面板：完成率、逾期率、按人归属、近 7 天图、逾期未完成明细 | DSH 插件（host + client） |
| `feishu-tasks/` | 任务读写面板：清单/任务 CRUD、指派、完成、OAuth 个人授权 | DSH 插件 |
| `feishu-deepseek-bot/` | 飞书对话机器人：长连接收消息 → DeepSeek → 工具读写多维表格和任务 | Python 独立进程 |
| `attendance-board/` | 考勤统计面板：从飞书考勤或导出报表按人汇总 | DSH 插件 |

## 快速了解

- 架构、数据源、接口契约、部署、验收、踩坑 → [AGENTS.md](AGENTS.md)（给接手的 AI / 工程师看）
- 考勤面板的完整设计（数据管线 / 统计口径 / 坑）→ [attendance-board/ARCHITECTURE.md](attendance-board/ARCHITECTURE.md)
- 密钥与权限清单（只有名字，没有值）→ [SECRETS.md](SECRETS.md)；**本地密钥读取方式见第 0 节**
- 把仓库交给新的 AI 会话 → 直接粘贴 [PROMPT.md](PROMPT.md) 里的启动提示
- 本机改动同步进仓库 → `powershell -ExecutionPolicy Bypass -File tools\sync-from-local.ps1`（见 [tools/](tools/)）
- 各目录内还有自己的 `README.md`

## 安全

- 本仓库应为公开或仅限团队，**永远不要**提交 `.env`、`*.log`、`.state.json`
- 真实密钥只放两处：本机 `feishu-deepseek-bot/.env`、服务器 `/opt/dongbo/app/.env`
- 若你确实需要把密钥入库，请先 `gh repo edit --visibility private`，并立即轮换这些密钥
