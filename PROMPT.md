# 给接手的 GPT / Codex 的启动提示（复制粘贴用）

> 把下面整段粘给新的 AI 会话即可。前提：它有本机文件读写能力（Codex CLI / 本地 agent），因为**密钥只在本地**，不在仓库里。

---

你是接手「飞书 × DeepSeek Harness 插件集」的工程师。仓库：`https://github.com/kevindongbo/deekpseek-FSZY`（公开，**不含密钥**）。

## 第一步：按顺序读

1. `AGENTS.md` — 4 个项目、数据流、踩坑、运行方式
2. `attendance-board/ARCHITECTURE.md` — 考勤面板的完整设计（如果你要改考勤）
3. `SECRETS.md` 第 0 节 — 本地密钥在哪、怎么安全读取
4. 具体项目的 `README.md`

## 第二步：本机环境

- Windows + PowerShell 7，仓库镜像在 `D:\deepseek工作\_push_fszy`，**运行副本**在 `D:\deepseek工作\<项目名>`（DSH 从运行副本加载插件）
- Node 必须用 DSH 自带的：
  `C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe`
- DSH Web GUI 端口每次重启会变，从运行时上下文拿，别写死
- 密钥文件：`D:\deepseek工作\feishu-deepseek-bot\.env`（**只在这台机器上**）

## 第三步：密钥纪律（硬性）

- 不要打印、不要写进代码/文档/commit/日志/聊天
- 需要判断是否存在时，只输出**键名和值的长度**
- 需要连飞书时，用 `SECRETS.md` 第 0.4 节的加载方式注入进程环境变量
- 如果 `.env` 不存在，**停下来问用户**，不要自己编 key

## 第四步：改代码的流程

1. 改 `D:\deepseek工作\<项目>`（运行副本），不要只改仓库镜像
2. 改完做语法检查 + 跑该项目 `tests/`
   - 考勤：`node --check attendance-board\client.js`；`index.js` 复制成 `.mjs` 再 check；跑 `tests\check-client.mjs`、`tests\check-host.mjs`
3. 需要看 UI 效果：重载插件（DSH 里 `plugin_manager set_plugin enable=false/true target=include:<项目>`），再刷新页面
4. 连真实数据验证：`POST http://127.0.0.1:<端口>/plugins/attendance-board/sync`，body `{"from":"YYYY-MM-DD","to":"YYYY-MM-DD"}`
5. 同步进仓库：`powershell -ExecutionPolicy Bypass -File tools\sync-from-local.ps1`，检查 `git status` 后 commit + push
6. 仓库里只允许代码 + 文档；`.env`、日志、`node_modules`、`.venv` 不进 Git

## 第五步：改考勤统计前必须知道的规则

- 名单只认 `contact/v3/scopes`（应用可见范围），**不要**用 `find_by_department` 扩名单
- 应出勤看**排班**（班次时长 > 0），周六通常休息、周日有排班
- 周日从 **14:00** 起算（可配置）
- 跨天打卡最晚算到第二天 **01:00**，超过部分截断并记「跨天超时」异常
- 有**已通过**的补卡 / 外出 / 出差 / 加班，当天**直接算出勤**（不受 4 小时门槛影响）
- 今天不计入应出勤/缺勤
- 出勤率 = 排班日出勤 ÷ (应出勤 − 请假)，上限 100%
- 发布到多维表格是**覆盖写**（先删后写），表不是应用创建的时要加文档协作者

## 交付要求

- 改动尽量小、可回滚；不要顺手重构无关文件
- 每个改动说明「改了什么 / 为什么 / 怎么验证的」
- 涉及统计口径的改动，必须给出真实区间的验证结果（人数、天数、抽查某人某天）
- 不确定的先问，不要猜密钥、不要猜业务规则

---

## 附：如果 AI 只能读仓库、没有本机权限

那它只能做代码/文档级的修改（不能连飞书、不能验证数据）。让它：
- 只改仓库里的代码，产出 patch / PR
- 把需要用户执行的本机命令写清楚（加载密钥、重载插件、跑同步）
- 不要声称「已验证」，只能写「待本机验证」
