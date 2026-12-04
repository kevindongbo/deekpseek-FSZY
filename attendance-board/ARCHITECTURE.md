# 考勤统计面板 — 架构与接手说明

> 这是 `attendance-board/` 的深水区文档。先读仓库根目录的 [`AGENTS.md`](../AGENTS.md) 了解整体，再读这里。
> 所有密钥都不在仓库里，读取方式见 [`SECRETS.md`](../SECRETS.md)。

## 0. 一句话

一个 **DSH 插件**（host + client 两个半边）：host 用飞书**应用身份**拉考勤/审批数据、解析成报表矩阵、并可发布到多维表格；client 负责解析报表（同步结果或导入的 xlsx/csv）、计算统计口径、渲染左侧栏面板。

它不是独立网站，没有自己的服务进程——路由挂在 DSH 的 Web 服务上，页面是 DSH Web GUI 里的一个 slot。

## 1. 运行位置与入口

| 项 | 值 |
| --- | --- |
| 侧栏入口 id | `attendance`（`client.js` 末尾 `ctx.slots.register({name:'sidebar.panellist', id:'attendance'})`） |
| 主面板 slot | `main` / key `attendance` |
| 同步路由 | `POST /plugins/attendance-board/sync` |
| 发布路由 | `POST /plugins/attendance-board/publish` |
| locale 命名空间 | `attendance-board`（`ZH` / `EN` 两个字典在 `client.js` 顶部） |
| 本机运行副本 | `D:\deepseek工作\attendance-board`（DSH 以 linked bundle 方式安装，改完要重载插件） |
| 仓库位置 | 本目录（GitHub `kevindongbo/deekpseek-FSZY` 的镜像，不含密钥） |

**路由安全**：两个路由都只监听本机，并校验 `Origin` 与 `Host` 一致（同源）。不要把 DSH 端口暴露到公网。

## 2. 文件地图

| 文件 | 作用 | 关键函数 |
| --- | --- | --- |
| `index.js` | Host 半边（ESM） | `loadCredentials` / `feishu` / `requestJson` / `pullAttendance` / `buildMatrix` / `publishBoard` / `handleSync` / `handlePublish` / `apply` |
| `client.js` | Client 半边（`window.__ModuleLoader__` 模块） | `parseXlsx` / `parseDelimited` / `buildModel` / `readPerson` / `createPage` / 末尾 `__attendanceBoard` 导出（测试用） |
| `package.json` | DSH bundle 清单 | `dsh.bundle.patch` + `dsh.client`（platform web、immediately、inject locale+sidebar）、`exports` |
| `cordis.patch.yml` | 往 DSH 配置里插入插件行 | `id: attendance-board` / `name: '@local/attendance-board'` |
| `locale/zh.json` `locale/en.json` | 面板文案（client 里也有内联字典） | — |
| `icon.svg` | 侧栏图标 | — |
| `tests/check-host.mjs` | 飞书任务 → 矩阵、发布字段映射 | 纯函数测试，不联网 |
| `tests/check-client.mjs` | 解析 + 统计口径 | 用 `vm` 加载 `client.js`，取 `__attendanceBoard` |
| `tests/make-fixture.py` | 生成 `tests/fixtures/sample.xlsx` | Python + openpyxl |

## 3. 同步接口契约

请求：

```http
POST /plugins/attendance-board/sync
Content-Type: application/json

{ "from": "2026-11-01", "to": "2026-11-30" }
```

成功响应：

```json
{
  "ok": true,
  "matrix": [ /* 表头两行 + 每人一行 */ ],
  "meta": {
    "days": ["2026-11-01", "..."],
    "people": 14,
    "remedies": 8, "outings": 18, "leaves": 7, "overtime": 1,
    "from": "2026-11-01", "to": "2026-11-30"
  }
}
```

失败响应（HTTP 仍是 200，`ok:false`）：

```json
{ "ok": false, "error": { "code": "99991672", "message": "...", "logId": "...", "denied": true, "network": false } }
```

`matrix` 是**三块日期列**的宽表，和飞书导出的「考勤月度汇总」同构，client 用同一套解析：

```
第 1 行：[姓名] [部门] [排班时间×N] [打卡时间×N] [每日考勤结果×N]
第 2 行：['']  ['']   [日期×N]     [日期×N]     [日期×N]
第 3 行起：每人一行
  排班时间      09:00-23:57（休息日 '-'）
  打卡时间      09:05,18:30（外勤打卡带「外勤」后缀，无打卡 '-'）
  每日考勤结果  正常(09:05),正常(18:30);补卡上班(09:00);外出(16:00-19:00)
```

`每日考勤结果` 里的 token 用 `label(detail)` 表示，分号分隔多个 token。client 的 `parseStatusTokens` + `classifyLabel` 负责分类：`normal / missing / notClocked / leave / outing / overtime / remedy / absent / late / early / noNeedCheck / other`。

## 4. Host 数据管线（`index.js`）

`pullAttendance(from, to)`：

1. `loadCredentials()`：`process.env` → `FEISHU_ATTENDANCE_ENV` 指向的 `.env` → 默认 `D:\deepseek工作\feishu-deepseek-bot\.env`。取 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` / `FEISHU_ATTENDANCE_BITABLE_APP_TOKEN || BITABLE_APP_TOKEN`。
2. `tenantToken()`：`POST /auth/v3/tenant_access_token/internal`。
3. **名单**：`GET /contact/v3/scopes`（分页）→ `contact/v3/users/batch`（50/批）→ 部门名 `contact/v3/departments/batch`。
   **只认 scopes**：`find_by_department` 会返回应用可用范围之外的人（他们没有任何考勤记录），不要用它扩充名单。
4. `POST /attendance/v1/user_tasks/query`：`employee_type=employee_id`，`user_ids` 是**通讯录 user_id**（不是 open_id）。返回每天每人的 `records[]`，含 `check_in_record.check_time`（epoch 秒）、`check_out_record`、`check_in_result`（`Normal/Lack/Late/...`）、`check_in_shift_time`/`check_out_shift_time`（排班起止，epoch 秒）。
5. `POST /attendance/v1/user_task_remedys/query`：已通过补卡，`status: 2`，`check_date_type: 'PeriodTime'`，时间范围用**epoch 秒字符串**（不是日期字符串）。
6. `POST /attendance/v1/user_approvals/query`：`check_date_from/to` 是**整数** `20261101`，`check_date_type:'PeriodTime'`。返回 `outs / trips / leaves / overtime_works`。同一审批会按覆盖日期重复返回，所以只保留开始日期那一条。
7. `buildMatrix()`：按日期桶聚合 → 三块日期列 + 部门 + token 合并（补卡/外出/出差/加班）。

`publishBoard(from, to, rangeLabel, rows)`：

1. 找 app 下的表：`GET /bitable/v1/apps/{app_token}/tables`，找名字 `考勤统计`；没有就 `POST .../tables` 建表（字段见下）。
2. `POST .../tables/{table_id}/records/batch_delete`（先分页列出全部 record_id，≤500/批）。
3. `POST .../tables/{table_id}/records/batch_create`（≤1000/条，代码按 500 分批）。
4. 返回 `{count, table, appToken, url}`，url 由 `tenant/v2/tenant/query` 的域名拼出：`https://<domain>/base/<app_token>?table=<table_id>`。

**发布是覆盖写**：每次先清空再写，表里只有最近一次发布的内容。需要历史就复制表。

## 5. 统计模型（`client.js` 的 `buildModel`）

输入是上面的矩阵（或导入的 xlsx/csv），输出 `analysis = {people, dates, workdays, daily, stats, rules}`。

### 5.1 解析

- 找表头行（含「姓名」），识别三种日期块：`排班时间` / `打卡时间` / `每日考勤结果`（也兼容只有一两种块的旧报表）。
- `parseDateHeader` 支持 `2026-11-02`、`11-02`、`11月2日` 等；`uniqueDates` 去重。
- `parsePunches`：`09:05,18:30`、`09:05→18:30`、带「外勤」后缀。
- `parseStatusTokens`：`正常(09:05)`、`外出(16:00-19:00)`、`病假(1天)`、`补卡下班(23:00)`。
- 没有 `每日考勤结果` 块时，`deriveTokensFromPunches` 用打卡推断正常/迟到/早退。

### 5.2 统计口径（默认值都能在「统计规则」里改）

| 规则 | 默认 | 逻辑 |
| --- | --- | --- |
| 单日有效出勤 | 4 小时 | 当天工时 ≥ 4h 算出勤；**有已通过的补卡/外出/出差/加班时直接算出勤**，不看工时 |
| 排班决定应出勤 | — | `排班时间` 块里班次时长 > 0 的天才算应出勤；周六通常是零长度班次（休息），周日有排班 |
| 周日上班时间 | 14:00 | 周日班次即使写 09:00，也从 14:00 起算（影响工时口径与迟到判断） |
| 跨天打卡截止 | 01:00 | 下班打卡跨到第二天：工时截到 01:00，超过部分不计，并标记「跨天超时」异常 |
| 今天 | — | 不计入应出勤/缺勤（还没结束），只显示打卡与工时 |
| 迟到/早退 | 关闭 | 打开后按排班起止（或规则里的上下班时间）推断 |

- **工时**：把「打卡首尾区间 + 外出/出差/加班区间」做**并集**（`unionMinutes`），重叠不重复计；超过跨天截止的部分裁掉。
- **出勤率** = 排班日出勤天数 ÷ (应出勤 − 请假)，上限 100%。
- **缺勤天数** = 应出勤 − 出勤 − 请假。
- **应出勤工时**：`工作日 × 8 小时` 估算（不按 23:57 的班次长度，否则所有人出勤率会被压得很低），显示带 `≈`。
- **异常天数**：缺卡/未打卡/缺勤/迟到/早退/工时不足/跨天超时，按天去重。

### 5.3 聚合与展示

- `stats`：人数、应出勤天数、缺卡、缺勤、异常人数、平均出勤率、每日 `daily[]`。
- 面板：环形出勤率 + 5 个迷你指标 + 每日出勤柱状图（悬浮显示人数/应出勤）+ 人员表格。
- 表格默认 7 列（姓名/部门/出勤/缺勤/工时/出勤率/异常），缺卡/未打卡/请假/外出折叠在「更多列」里；行可展开看每日明细。
- 导出 CSV 与「发布到飞书」共用 `buildShareRecords` 口径。

## 6. 发布到多维表格

表名 `考勤统计`，字段（type 1=文本，2=数字）：

| 字段 | 类型 |
| --- | --- |
| 姓名 / 部门 / 统计区间 / 出勤率 / 更新时间 | 文本 |
| 出勤天数 / 缺勤天数 / 工时 / 缺卡 / 补卡 / 外出 / 请假 | 数字 |

- 应用需要 `bitable:app`；如果目标 base 不是应用创建的，要把应用加为该文档的协作者（「添加文档应用」）。
- 分享给同事：在多维表格里加协作者（可阅读），或把表放进团队共享文件夹。**权限是飞书侧人工操作，插件改不了。**

## 7. 开发与验证

本机 Node（DSH 自带，别用系统 node）：

```powershell
$node = 'C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe'

# 语法（index.js 是 ESM，node --check 对 .js 会按 CJS 解析，复制成 .mjs 再 check）
& $node --check .\client.js
Copy-Item .\index.js .\tests\_h.mjs -Force; & $node --check .\tests\_h.mjs; Remove-Item .\tests\_h.mjs

# 逻辑测试（不联网）
& $node .\tests\check-client.mjs
& $node .\tests\check-host.mjs
```

重载插件（Host/Client 都会重新加载，不需要重启 DSH）：

```text
plugin_manager set_plugin enable=false target=include:attendance-board
plugin_manager set_plugin enable=true  target=include:attendance-board
```

连真实飞书验证同步：

```powershell
$body = '{"from":"2026-11-01","to":"2026-11-30"}'
[IO.File]::WriteAllText("$env:TEMP\sync.json", $body, (New-Object Text.UTF8Encoding($false)))
curl.exe -s -X POST -H "Content-Type: application/json" --data-binary "@$env:TEMP\sync.json" `
  "http://127.0.0.1:<DSH端口>/plugins/attendance-board/sync"
```

**端口每次重启 DSH 会变**，从 DSH Web GUI 地址栏或运行时上下文取，不要写死。

### 渲染冒烟测试（可选，改 UI 后建议做）

面板是 React 组件，没有 jest。最省事的办法是用 `jsdom` + `react-dom/client` 真挂载一次，mock `fetch('/sync')` 返回一个小矩阵，然后断言关键区块存在（概览/趋势/表格行）。做法参考仓库历史提交里的 `render.mjs`（临时脚本，不入库）：

```
pnpm add react@18 react-dom@18 jsdom@25 --ignore-scripts
node render.mjs   # 加载 client.js → factory(require) → slots.register 捕获 Panel → createRoot 渲染
```

## 8. 踩过的坑（别再踩）

1. **名单只认 `contact/v3/scopes`**。用 `find_by_department` 会把应用可用范围外的人带进来（例如没有打卡记录的账号），用户会问「这人是谁」。
2. **`user_tasks` 会返回未来排班**（约 8~11 天）。不按 `date <= today` 过滤，就会把未来几天显示成「未打卡」。
3. **审批记录按天重复**。请假 2 天会在两天各返回一次，只保留开始日期，否则请假天数翻倍。
4. **补卡/审批查询的时间参数类型**：`user_task_remedys` 用 epoch 秒字符串 + `check_date_type:'PeriodTime'`；`user_approvals` 用整数日期 `20261101`。混用会报 `time_from invalid`。
5. **跨天打卡**：`lastPunch < firstPunch` 时 +1440；超过 01:00 的部分裁掉，并标异常。
6. **周日规则不要写死在工作日判断里**：应出勤看排班（班次时长），周日 14:00 只是工时/迟到的起算点。
7. **出勤率不能把周末算进分子**，否则会 >100%；现在的分母是排班日。
8. **`today` 不参与应出勤/缺勤**，否则每天上午所有人都是缺勤。
9. **发布是覆盖写**，不要指望保留历史；表不是应用创建的时要加协作者。
10. **DSH 侧栏图标**：icon 组件拿到的是 `{size, active}` 对象，不是数字；直接把对象当 width 会退化成 300×150 的巨图。
11. **客户端插件 HMR**：只有 `pnpm run dev:web` 在跑时才会热更新；否则改完要重载插件 + 刷新页面。
12. **不要把密钥写进代码/日志**：错误信息里带 token、请求头都要脱敏。

## 9. 换环境 checklist

- [ ] 新飞书应用：App ID / Secret 写进本地 `.env`（见 `SECRETS.md`）
- [ ] 开通权限并**发布版本**（权限变更不发布不生效）
- [ ] 应用可用范围包含要统计的人（否则同步看不到）
- [ ] `BITABLE_APP_TOKEN` 指向目标多维表格；应用有编辑权限（或加为文档协作者）
- [ ] 重载插件 → 面板选区间 → 看 `meta.people` 是否等于预期人数
- [ ] 抽查一个「有外出/加班/补卡」的人，确认当天算出勤
- [ ] 点「发布到飞书」，确认表里记录数与面板人数一致

## 10. 已知限制

- 应用身份只能看到「可用范围」内的人；范围外的人无法统计（不是代码问题）。
- `user_stats_datas`（应出勤时长等官方汇总）未接入，工时是估算值。
- 请假只按审批区间折算天数，不区分半天上下午的扣减细节。
- 加班只认审批通过记录，不按「打得晚」自动推断。
