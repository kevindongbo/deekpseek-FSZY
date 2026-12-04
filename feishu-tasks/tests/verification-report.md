# feishu-tasks 独立验收报告

- 验收时间：2026-11-04 22:1x（本机 Asia/Shanghai）
- 环境：DSH Web `http://127.0.0.1:61970`，插件 `D:\deepseek工作\feishu-tasks`（profile 里是 symlink，改源码即时生效）
- 身份：应用身份（.state.json 不存在，无个人令牌）
- 结论：**核心读写可用，但「个人授权」不可用 + 若干可复现缺陷**（见下）
- 只读约束：未改 index.js / client.js；新增文件仅本报告与 `e2e-last-run.log`（均在 tests/ 下）
- 测试数据：全部临时清单/任务已删除，最终 `GET api/lists` 为空、`api/tasks` total=0、`stats` 全 0；测试中误建的 `.state.json`（内容是 `{"user":null}`）已删除还原

## E2E 结果（PASS，18/18）

命令：

```powershell
& "C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe" "D:\deepseek工作\feishu-tasks\tests\e2e.mjs" "http://127.0.0.1:61970"
```

输出（存于 `tests/e2e-last-run.log`）：

```
origin http://127.0.0.1:61970, run mw276hf8
  ok   health ok
  ok   health has identity
  ok   create list
  ok   list appears
  ok   create task
  ok   read task
  ok   due date round-trips
  ok   assignee resolved
  ok   task in list
  ok   patch task
  ok   complete task
  ok   stats ok
  ok   stats sees done
  ok   status=done filter
  ok   reopen task
  ok   delete task
  ok   delete list
  ok   cleanup left nothing

E2E PASS
[exit=0]
```

E2E 未覆盖（所以缺陷 #4 未被发现）：无 tasklist 的 `api/tasks`（面板默认「全部任务」视图）、`api/tasks?q=`、`status=overdue`、清空截止、GET 方法语义、OAuth 路由、locale key。且 `status=done` 那条断言对空数组用 `every()` 恒真，偏弱。

## 宿主接口实测（字段够 client.js 用）

| 请求 | 结果 |
| --- | --- |
| `GET api/health` | `{ok, identity:{mode:'app'}, appId, redirectPath, lists:[], warning:''}` |
| `GET api/lists` | `{ok, mode:'app', lists:[]}` |
| `GET api/tasks?limit=5` | `{ok, mode, total, truncated:false, tasks:[]}` |
| `GET api/stats` | `{overall:{total,done,onTime,late,overdue,doing,rate,onTimeRate}, rows:[]}` |
| `GET api/users?ids=ou_3b9bfa7b1fa35a3cd11b2543241e0501` | `{id, name:"李南锐"}`，姓名解析正常 |
| 临时清单+任务后 `GET api/tasks?tasklist=…` | `total=1, truncated=false`，任务含 `dueText/dueAllDay/deadline/overdue/lateDays/assignees[].name/listNames/url`，逐项满足 client.js 渲染 |
| `PATCH api/task?guid=… {due:''}` | 清空成功（`dueText:''`，`dueAt:0`） |
| `status=done/todo/overdue`、`assignee` 过滤 | 均正确 |
| `PUT api/tasks` | 405（方法拒绝正确） |

英文 locale 需宿主提供的文案仍是中文（见缺陷 #7）。

## Locale key 核对

- client.js 里 66 个字面量 `t('…')` key：**ZH、EN 各 92 key，全部命中，无缺失**；EN 无中文残留、无与 ZH 完全相同的漏翻值。
- `LocaleRuntime.register/bind/subscribe` 契约已对照 DSH 内置 `@deepseek-ai/dsh-client-locale` 源码核实：`register(ns,'zh'|'en',dict)`、`bind(ns)`、`subscribe` 均存在且行为正确。
- 多余 key（无害）：`action.rename/action.cancel/error.oauth/error.unknown/stats.onTime` 等未使用；`zh-CN` 字典永不会命中（目录只有 zh/en，见缺陷 #12）。

## 缺陷清单（可当场复现）

### 1) 【高】个人授权回调路径不一致，OAuth 走不通
- 位置：`index.js:690`、`index.js:905`、`index.js:935`、`index.js:953-955` 用 `originOf(req) + ROUTE + 'oauth/callback'`；而真实路由在 `index.js:1024-1025` 注册为 `/plugins/feishu-tasks/api/oauth/callback`。`README.md:21` 也写的无 `api/` 地址。
- 复现：
  ```
  GET /plugins/feishu-tasks/api/oauth/start   -> 302 Location …redirect_uri=http%3A%2F%2F127.0.0.1%3A61970%2Fplugins%2Ffeishu-tasks%2Foauth%2Fcallback…
  GET /plugins/feishu-tasks/oauth/callback    -> 404 {"ok":false,"error":{"code":"not-found","message":"未知接口：/plugins/feishu-tasks/oauth/callback"}}
  GET /plugins/feishu-tasks/api/oauth/callback-> 200 正常的「缺少有效 code/state」回调页
  ```
- 影响：浏览器授权回来落在 404；若开发者后台按 README 登记的是无 `api/` 地址，则 token 永远兑换不了，「个人授权」功能整体不可用（health 里 `redirectPath`、面板 setup 提示、错误页显示的也都是错地址）。
- 建议：抽一个 `const CALLBACK_PATH = ROUTE + 'api/oauth/callback'` 供 authorize/token 兑换/health/error 页共用，并同步 README 与开发者后台；或在 dispatcher 加 `ROUTE + 'oauth/callback'` 别名（注意 redirect_uri 必须与后台登记字符串完全一致，两种改法都要统一）。
- 验证限制：真人登录的完整 OAuth 流程未跑（需要飞书账号交互），但路由不匹配已被 HTTP 实测确证。

### 2) 【中】GET 请求会改变状态（可被跨站触发）
- 位置：`index.js:832-838` 的 `action === 'complete'` 分支没有校验 `req.method`；`index.js:1035` 路由对任何方法生效。`index.js:960-966` 的 `handleLogout` 同样不限方法（`index.js:1026`）。
- 复现（临时任务，done=false）：
  ```
  GET /plugins/feishu-tasks/api/task/complete?guid=<临时任务>   -> 200 ok:true
  GET /plugins/feishu-tasks/api/task?guid=<临时任务>            -> done:true   ← GET 把任务完成了
  GET /plugins/feishu-tasks/api/oauth/logout                     -> 200 ok:true（并写出 .state.json）
  ```
- 影响：`sameOrigin()` 在无 Origin 头时直接放行（`index.js:664-669`），任意网页用 `<img src="http://127.0.0.1:61970/…/api/task/complete?guid=…">` 或直接访问链接就能改状态/退出登录；也违反 GET 幂等语义。任务 guid 不外泄时风险有限，但仍应修。
- 建议：complete/logout 只接受 POST，并 `sameOrigin` 校验（complete 已有，logout 需补）；GET 一律只读（405）。

### 3) 【中低】写接口 same-origin 校验不一致（CSRF）
- 位置：`index.js:736-740` `handleLists` 的 POST（创建清单）没有 `sameOrigin` 检查；`handleLogout`（`index.js:960`）也没有。对照：`POST /api/tasks`、`PATCH/DELETE /api/task`、`PATCH/DELETE /api/list` 都有校验。
- 复现：
  ```
  POST /plugins/feishu-tasks/api/list  Origin: http://evil.example  {"name":"x"}  -> 200 创建成功
  DELETE /plugins/feishu-tasks/api/list?guid=…  Origin: http://evil.example       -> 403（对照）
  POST /plugins/feishu-tasks/api/oauth/logout  Origin: http://evil.example         -> 200（应 403）
  ```
  浏览器侧可用 `Content-Type: text/plain` + JSON body 的简单请求绕过 CORS 预检。
- 建议：所有写路由统一走一个 `assertSameOrigin` 包装。

### 4) 【中】应用身份下默认「全部任务」视图恒为空
- 位置：`index.js:322-336` 的 `allTasks()`（`GET /task/v2/tasks`，tenant token 下对应用创建、指派给他人的任务返回空）；client 默认 `listGuid=''`（`client.js:909`）→ 首屏请求无 `tasklist`。
- 复现：应用身份建清单+1 条任务后
  ```
  GET api/tasks?tasklist=<清单>  -> total:1
  GET api/tasks                 -> total:0   ← 默认视图空
  GET api/stats                 -> 全 0
  ```
  面板首屏因此显示「换个筛选条件，或者新建一个任务」，与事实（清单里有任务）矛盾。
- 建议：host 在无 `tasklist` 时聚合可见清单的任务（遍历 `tasksOfList`），或 client 首次加载发现清单时自动选中第一个清单；同时给应用身份更准确的空状态文案；E2E 补测该路径。

### 5) 【低】`to=YYYY-MM-DD` 上界少了 59.999 秒
- 位置：`index.js:676` `msOfDay(..., true)` 生成 `23:59:00.000`（秒固定 0，而不是 23:59:59.999）。
- 影响：时间范围过滤与统计会漏掉当天 23:59:00–23:59:59 之间创建/完成的任务。
- 建议：上界取「次日 00:00 开区间」或 `23:59:59.999`。

### 6) 【低】任务行渲染出 `[object Object]`
- 位置：`client.js:509`、`client.js:511`
  ```js
  h('span', null, h(ListIcon, { size: 11 }) + ' ' + task.listNames.join(' / '))
  h('span', null, h(UserIcon, { size: 11 }) + ' ' + …join('、'))
  ```
  React 元素对象与字符串 `+` 会被转成 `"[object Object]"`。
- 影响：有清单/负责人的任务行 meta 显示 `[object Object] 清单名`、`[object Object] 负责人`，图标也不显示。
- 建议：用数组 children：`h('span', null, [h(ListIcon, { key: 'i', size: 11 }), ' ' + names.join(' / ')])`。
- 验证限制：本次浏览器端 Client 检查超时（见「未能验证」），属静态代码结论，但该运算符语义确定。

### 7) 【低】宿主硬编码中文，英文界面漏本地化
- 位置：`index.js:434`（`'应用'`）、`index.js:586`（`'未指派'`，会显示在按人统计表）、`index.js:52-55`（`hintFor` 中文提示，会显示在错误详情）、`index.js:692/696`（身份名兜底）、`index.js:699`（`'(未命名清单)'`）、`index.js:654/660/741/1020` 等错误消息。
- 影响：EN 界面里「未指派」行、错误 hint 仍是中文；client.js 自身 92 个 key 已全部翻译。
- 建议：宿主返回 `code`/结构化字段，由 client 从 locale 取文案；或宿主接受 `locale` 查询参数。

### 8) 【低】`truncated` / 统计上限语义偏差
- 位置：`index.js:809` `truncated: items.length > hydrated.length` 会把「详情拉取失败被丢弃」误报为截断；`index.js:876` 统计只 hydrate 500 条且无任何截断提示。
- 建议：截断按 `items.length > limit` 判断；统计返回 `truncated` 或调大上限。

### 9) 【低】缓存/待办表无上限
- 位置：`index.js:338-339` `detailCache` 只按 90s TTL 读取、不淘汰旧条目；`index.js:685-687/907` `pendingStates` 只在回调时删除，过期条目永不清理。
- 影响：长期运行内存缓慢增长（detailCache 按任务数、pendingStates 按授权点击次数）。
- 建议：定时 prune / Map 上限 / LRU。

### 10) 【低】README 与实现不符：按时率未展示
- README（第 7 行）称面板有「每人完成率、按时率、逾期数」，但 `PeopleTable` 只有 人员/总数/完成/逾期/完成率（`client.js:866-899`）；宿主已算的 `onTimeRate` 与 locale `stats.onTime` 未被使用。
- 建议：补一列「按时率」或修正 README。

### 11) 【低】编辑非全天任务会重写截止时刻
- client 抽屉只有日期输入（`client.js:673-679` 每次 PATCH 都带 `due`/`dueAllDay`），host 对非全天按当地 18:00 换算（`index.js:410`）。只改标题/描述也会把原截止时刻改成 18:00。
- 建议：仅在 due 实际变化时才提交 due；或增加时间选择。

### 12) 【极低】冗余 locale 注册 / 未用 key
- `client.js:1442-1444` 额外注册 `'zh-CN'`：LocaleRuntime 目录只有 `zh`/`en`，active 只会是 zh/en，该字典永不命中（无害；要支持 zh-CN 需 `addLanguage`）。
- `action.cancel`、`action.rename`、`col.assignee`、`col.due`、`col.status`、`field.members`、`field.none`、`hint.noList`、`error.oauth`、`error.unknown`、`stats.onTime` 等 key 未使用（无害）。

## 未能验证的点

1. **浏览器内实际渲染 / 侧边栏注册**：`cordis_inspect_query` 的 Client `Slots.listSubTree`、`Theme.listTokens` 均 10s 超时（提示页面未连接）；`GET /` 未带会话返回 401。因此「侧边栏图标出现、点击打开面板、浅色/深色样式、缺陷 #6 的目视效果」未实测，仅做了静态核对（slot 名 `sidebar.panellist`/`main` 的用法与 DSH 模板/README 一致；`client.js` 通过 `node --check`）。
2. **个人授权全流程**：需要真人飞书登录，未执行；但回调路由不匹配已确证（缺陷 #1）。因此 user token 下的 `api/users?q=` 姓名搜索、按人统计身份解析未实测。
3. **应用身份 `GET /task/v2/tasks` 的飞书侧语义**：只确证 tenant token 下返回空；未能确认是飞书 API 限制还是权限配置，缺陷 #4 的修复需要按实际语义选聚合方案。
4. **大量任务（>300/400/500）的分页与截断**：未造数测试（避免大量飞书数据），`truncated`、`hydrate` 上限只做静态阅读。
5. **缺凭证/令牌过期/权限不足时的错误路径**：未构造（会动到运行中凭据/身份），仅静态阅读。

## 清理状态

- 临时清单/任务：全部删除；最终 `api/lists=[]`、`api/tasks` total=0、`stats` 全 0。
- `.state.json`：测试前不存在；被 GET logout 探测写出 `{"user":null}` 后已删除还原。
- 本地产物：`tests/verification-report.md`（本文件）、`tests/e2e-last-run.log`；其余临时 probe 文件已删除。
- 未发任何飞书消息、未重启 DSH、未操作 feishu-deepseek-bot 进程。

---

# 第二轮复验（Lead 修复后）

- 复跑：`tests/regressions.mjs` **17/17 PASS**（`tests/regressions-last-run.log`）；`tests/e2e.mjs` **18/18 PASS**（`tests/e2e-last-run.log`），均 cleanup left nothing。
- 结论：修复项 1–6、8、9 的改动本身**验证通过**；但复验发现 **1 个高优未解决问题（面板编辑保存必失败）+ 1 个中优（按人统计完成率恒 0，新加「按时率」列无效）**，因此不建议直接交付。

## 修复项验证（通过）

| 修复 | 验证结果 |
| --- | --- |
| 1 OAuth 路径 | `health.redirectPath` = `…/plugins/feishu-tasks/api/oauth/callback`；`GET api/oauth/start` 302 且 `redirect_uri` = `…/api/oauth/callback`；新回调路由 200 HTML；**旧路径 `/oauth/callback` 别名 200 HTML（非 404）**；README 已改新地址 |
| 2 GET 改状态 | `GET /api/task/complete?guid=…` → **405**，任务 `done` 保持 false；`GET /api/oauth/logout` → **405**，未写 `.state.json`；`POST` 仍正常 |
| 3 sameOrigin | `POST /api/list`、`POST /api/task/complete` 带 `Origin: http://evil.example` → **403**，且确认没有创建清单 |
| 4 默认聚合 | 6 清单/6 任务：`GET api/tasks` total=6、6/6 命中、`truncated=false`、`listNames` 正常；`limit=2` → total=2/truncated=true；`status=done`、`q` 在聚合视图均正确；`GET api/stats` total=6、done=1、`sampled=false` 字段存在 |
| 5 日期上界 | `index.js:685-687` 已用 23:59:59.999（静态确认；「当天最后一分钟」无法造数，仅静态） |
| 6 `[object Object]` | 写法已正确：`h('span', {…}, h(ListIcon,{size:11}), ' '+names)`（数组 children，不再做元素+字符串）；仅缺 CSS，见下 |
| 8 dueDirty | 逻辑正确（`openTask` 置 `dueDirty:false`，日期/全天变更才 `dueDirty:true`，edit 时非 dirty 不带 due）。host 侧实测：只发 summary 时 `dueAt` 不变；显式改日期/切全天/清空 due 均正确。**但整体编辑仍被高优 #1 阻断** |
| 9 缓存 | `detailCache` 超 600 淘汰至 500（`index.js:352-357`）；`pendingStates` 每次发起授权清过期项（`index.js:951-953`） |

## 仍未解决 / 新发现

### 【高】PATCH 带 assignees 必失败（飞书 update_fields 不支持 members），面板「保存编辑」不可用
- 位置：`index.js:497-504`（members 分支 push `'members'`）+ `client.js:680-684`（编辑抽屉**每次** PATCH 都带 `assignees`，即使没改负责人）。
- 复现（临时清单+任务，已清理）：
  ```
  PATCH api/task?guid=<task>  {"summary":"x","assignees":["ou_3b9…0501"]}
  -> HTTP 200 {"ok":false,"error":{"message":"Invalid Param 'update_fields'. Only 'agent_task_progress', 'agent_task_status', 'completed_at', 'custom_complete', 'custom_fields', 'description', 'due', 'extra', 'is_milestone', 'mode', 'repeat_rule', 'start', 'summary', 'text_deliveries' are supported."}}
  ```
  任务所有字段均未改变（整请求被拒）；`assignees:[]` 同样失败；不传 assignees 的 PATCH 正常。
- 影响：看板「任务详情→保存」必弹错，标题/描述/截止/负责人编辑全部不可用（E2E 的 PATCH 没发 assignees 所以一直没暴露）；也让 #8 的修复在端到端上无效果。
- 建议：`update_fields` 去掉 `'members'`，成员变更改用 task v2 的 `add_members` / `remove_members` 单独接口（按 `current.members` 与目标 diff 增删）；并补测试：带 assignees 的 PATCH 必须成功。
- 说明：**原有实现问题，非本次改动引入**，但属交付阻断级。

### 【中】按人统计 `done` 恒为 0 → 每人完成率恒 0%，新加「按时率」列恒显示 —
- 位置：`index.js:594-611`（`row[status] += 1` 但**从未** `row.done += 1`；`rate=row.done/total`、`onTimeRate=row.done?…:0`），`client.js:904-905` 展示。
- 复现：清单+1 任务（指派 李南锐）→完成→`GET api/stats?tasklist=…` → `overall.done=1`，但 `rows[0]={total:1,done:0,onTime:1,rate:0,onTimeRate:0}`；面板显示完成率 0%、按时率 —。
- 建议：`task.done` 时 `row.done += 1`（或循环后 `row.done = row.onTime + row.late`），补回归断言。
- 说明：原有缺陷（上一轮遗漏），新列把它放大。

### 【中低】默认视图聚合的性能与重复
- 实测（6 个清单 × 1 任务）：`GET api/tasks` 默认视图冷 **2897ms** / 暖 **2650ms** / **3108ms**；`GET api/stats` **2504ms** / **2402ms**；单清单视图 753ms；`api/health` 369ms、`api/lists` 280ms。耗时约每清单 +400ms（`tasksOfList` 串行）。
- 面板每次刷新 `Promise.all` 发 health/lists/tasks/stats，其中 tasks 与 stats **各自完整聚合一遍**（各做 N 次清单扫描），默认视图约 2.6–3.1s，清单多时线性变差。
- 建议：聚合结果做 5–10s 单飞缓存并共享给 `/api/tasks`、`/api/stats`（health 也可复用）；或对 N 个 `tasksOfList` 分批并行（4–5 并发，注意飞书限流）；或 client 有清单时默认选中第一个清单以避开聚合。
- 另：聚合只在 `allTasks()` 为空时触发（`index.js:783`），若某天 tenant token 能返回部分任务，清单里的任务会被漏掉（低风险）。

### 【低】`meta-inline` 缺 CSS，图标与文字会上下两行
- `client.js:510/515` 用了 `dsh-ft-meta-inline`，但 `css()` 中没有该规则；`svg()` 的内联样式是 `display:block`，该 span 作为 flex item 会被块化 → 图标独占一行、文字换到下一行。
- 建议：加 `p + '-meta-inline{display:flex;align-items:center;gap:4px;}'`。`[object Object]` 本身已修好。
- 说明：无浏览器控制，属静态判断（Client inspect 仍超时）。

### 【低/遗留】英文界面仍有宿主中文
- `index.js:441`（`'应用'`）、`index.js:593`（`'未指派'`，实测 rows.name=「未指派」）、`hintFor` 中文提示（会进错误详情）、`'(未命名清单)'` 等；上轮 #7 未处理。仍在的 #12（冗余 `zh-CN` 注册、若干未用 locale key）无害。

### 【提示】旧回调别名只是兜底
`GET /plugins/feishu-tasks/oauth/callback` 别名已生效（不再 404），但 authorize 现在只送新 `redirect_uri`：若开发者后台只登记旧地址，飞书授权页会直接报 redirect_uri 不匹配、到不了回调。README 已改为新地址，需确保后台登记的是 `…/api/oauth/callback`。

## 本轮清理

- 复验产生的临时清单/任务全部删除（最终 `lists=[]`、`tasks` total=0、`stats` 全 0）；`.state.json` 未产生、`.error.log` 不存在。
- 新增/更新：`tests/regressions-last-run.log`、`tests/e2e-last-run.log`、本报告；未改 index.js/client.js；未发飞书消息、未重启 DSH、未动 bot 进程。
- 仍未验证：浏览器内实际渲染（Client Slots/Theme inspect 10s 超时、`GET /` 401）；真人 OAuth 全流程；>400/500 任务截断场景。

---

# 第三轮复验（PATCH 负责人 + 统计 done + 聚合缓存）

- 复跑：`tests/regressions.mjs` **21/21 PASS**（`tests/regressions-last-run.log`）；`tests/e2e.mjs` **18/18 PASS**（`tests/e2e-last-run.log`），均 cleanup left nothing。
- 结论：**两个阻断项已修复并验证通过，可以交付**。仅剩 1 个低级别缓存竞态（见下，建议下一轮修，不阻塞）。

## 修复项验证（手工压测，临时数据已清理）

| 修复 | 结果 |
| --- | --- |
| PATCH 带 assignees 加人 | `PATCH {"summary":…,"assignees":[ou_…]}` → ok:true，fresh detail assignees=[李南锐]；重复 id `[A,A]` 去重后只加 1 个 ✓ |
| PATCH 清空 assignees | `{"assignees":[]}` → ok:true，assignees=[] ✓ |
| 不传 assignees 的普通 PATCH | summary 修改成功，负责人保持原样（未被误改）✓ |
| 带上分/不分 due 的客户端式编辑 | `{"summary","description","assignees":[A],"due":"2026-12-31","dueAllDay":true}` 一次成功：due=2026-12-31/全天、assignee=李南锐、summary 更新 ✓ |
| 仅 assignees 的 PATCH | ok:true，summary 不变、负责人更新 ✓ |
| 非法 open_id | ok:false，Feishu 报 `'ou_…' is not a valid user id.`；任务 summary/负责人均未被改（先 sync 后 PATCH，无半更新）✓ |
| stats row.done | 聚合视图：李南锐 total=2/done=2/rate=100/onTimeRate=100；单清单：total=1/done=1/rate=100/onTimeRate=100；overall done=2 ✓（第二轮「完成率恒 0 / 按时率恒 —」已修复） |
| meta-inline CSS | `client.js:260` 已加 `display:flex;align-items:center;gap:4px;` ✓（视觉未能验） |

## 聚合缓存（重点）

- **正常「写完立刻刷新」无旧数据**：先 warm 缓存，再 create/patch/complete/delete 任务、删清单，立即 GET `/api/tasks` 与 `/api/stats` 均能看到最新结果（缓存写请求入口失效生效）✓
- **缓存与过滤/单清单一致性**：warm 后 `status=done/todo`、`assignee`、`limit`（total=1/truncated=true）、`q` 均正确；默认聚合视图与各清单视图并集完全一致 ✓
- **性能（5 清单 × 1 任务）**：冷 `tasks` 2340ms → 紧随的 `stats` **1ms**（单飞缓存命中）；热 `tasks` 2ms、热 `stats` 1ms；面板式 4 请求并发刷新：冷 **2273ms**、热 **379ms**。相比第二轮（tasks 2.8s + stats 2.7s 重复聚合）明显下降。冷启动仍 O(清单数)≈每清单 +400ms（>6s 间隔后再刷新仍是冷），属已知成本。

## 剩余问题

### 【低】聚合缓存竞态：若写请求发生在聚合「进行中」，新数据会被旧缓存挡住 ≤6s
- 原因：`invalidateAggregate()`（`index.js:348-350`）只清 `aggCache`，不清/不取消 `aggPending`（`index.js:346/352-378`）；进行中的聚合完成后仍会写回 `aggCache`。
- 复现（5 清单，已实测）：先写一次使缓存失效 → 立即发起 `GET /api/tasks`（聚合约 2.6s）→ 1.5s 后 POST 新建任务到已扫描过的清单 → 等两个请求都结束后立刻 `GET /api/tasks`：**新任务看不到**（in-flight total=5、不含新任务），等 6.5s TTL 过期后才出现（`afterTtlHasT7=true`）。
- 影响：用户点刷新后、在加载的 2–3s 内又新建/删除任务时，面板的下一次自动刷新可能短暂（≤6s）看不到刚建的任务；正常操作顺序（等加载完再操作）不受影响。
- 建议：加 generation/epoch：`invalidateAggregate()` 里 `aggGen++` 且 `aggPending=null`；聚合完成写缓存前判断 `gen === aggGen`，不一致就丢弃（并让下次请求重新聚合）。
- 附带：缓存未按身份区分（`OAuth 回调`是 GET 不触发失效），登录后 ≤6s 内默认视图可能短暂是应用身份数据；同样可被 generation/按 mode 失效覆盖。

### 【提示】其它
- 非法 assignee 会连带阻断同一次编辑里的标题/截止修改（sync 在 PATCH 前），用户看到错误即知，行为可接受。
- 多负责人「同时一增一删」因只有 1 个可用真实 open_id 未实测（差分逻辑静态确认）。
- 宿主中文文案（'未指派' 等，`index.js:483/663/778` 附近）按约定遗留；`sampled` 仍把详情失败计入（极低）。

## 本轮清理

- 临时清单/任务全部删除（最终 `lists=[]`、`tasks` total=0、`stats` 全 0）；`.state.json`/`.error.log` 均不存在。
- 更新 `tests/regressions-last-run.log`、`tests/e2e-last-run.log`、本报告；未改 index.js/client.js；未发飞书消息、未重启 DSH、未动 bot 进程。
