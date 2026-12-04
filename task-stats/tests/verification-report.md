# task-stats 验收报告（独立数字复算 + 代码审查）

- 验收时间：2026-11-04 23:1x–23:4x（Asia/Shanghai）
- 对象：`D:\deepseek工作\task-stats`（@local/task-stats，侧边栏 order 25；profile 里是 symlink `D:\deepseek工作\task-stats`，已进 bundles）
- 数据源：飞书多维表格 `FpPXbPlBMaEAFnsCgxecpwUNn1c / tblruosl6oChmwaP`（任务明细）
- 方法：用 bot 的 `.venv` + `feishu_api.py/config.py` 直接读表（只读），**独立实现**一遍统计口径；同时调用插件 `/api/overview`、`/api/person` 比对；脚本全部在 `task-stats/tests/` 下。
- 约束：未改 index.js/client.js；未写入/删除多维表格记录；未动 bot 进程；未重启 DSH。

## 结论：需修（小修）

核心数字口径**完全正确**：给定基线可从 77 条快照逐项复现；live 数据上插件 API 与我独立重算逐项一致；个人逾期集合严格一致且按截止时间升序。读接口健壮（异常输入不 500，缓存/fresh 语义正确）。

但客户端有 6 个可复现缺陷（1 个中低性能 + 5 个低），其中「刷新后所有请求强制 fresh=1 → 每次交互 6–10s」建议交付前修。

## 一、数字比对（全部一致）

### 1. 基线快照（77 条）——从 `tests/_records.json` 独立重算
| 指标 | Lead 基线 | 我的重算 | 结果 |
| --- | --- | --- | --- |
| 全部 总/已/未/按时/完成但逾期/未完成且逾期 | 77 / 67 / 10 / 33 / 34 / 7 | 77 / 67 / 10 / 33 / 34 / 7 | 一致 ✅ |
| 全部逾期率 | 53.2% | 41/77 = 53.2% | 一致 ✅ |
| 2026-11 总/已/未/按时/完成但逾期/未完成且逾期 | 9 / 1 / 8 / 1 / 0 / 6 | 9 / 1 / 8 / 1 / 0 / 6 | 一致 ✅ |
| 2026-11 逾期率 | 66.7% | 6/9 = 66.7% | 一致 ✅ |

### 2. live 数据（78 条）——插件 API vs 同一时刻独立重算
| 指标 | API | 我的重算 | 结果 |
| --- | --- | --- | --- |
| 全部 总/已/未/按时/完成但逾期/未完成且逾期 | 78 / 69 / 9 / 35 / 34 / 7 | 78 / 69 / 9 / 35 / 34 / 7 | 一致 ✅ |
| 全部 未完成且逾期 / 逾期率 | 7 / 52.6% | 7 / 41/78=52.6% | 一致 ✅ |
| 2026-11 总/已/未/按时/完成但逾期/未完成且逾期 | 10 / 3 / 7 / 3 / 0 / 6 | 10 / 3 / 7 / 3 / 0 / 6 | 一致 ✅ |
| 2026-11 逾期率 | 60.0% | 6/10 = 60.0% | 一致 ✅ |
| source.recordCount | 78 | 78 | 一致 ✅ |

**为什么和基线不同（可解释的漂移）**：台账是 live 同步表，验收期间被其他任务的实跑验证写入了 1 条、完成了 1 条：
- 新增：`204b5031…`「【DSH 验证】任务读写已接通」（done、未逾期、created 2026-11-04 22:38）
- 变更：`23c53cba…`「E2E 验证任务 mw270ks3」未完成 → 已完成（completed 1793803079426）
→ 总 +1、已完成 +2、未完成 -1、按时 +2；11 月 +1 总 / +2 已，正好解释基线→live 的差异。**不是我造的测试数据**（我只读表）。

### 3. 口径关键点
- ✅ 完成但逾期 vs 未完成且逾期：按表内「是否已逾期」公式字段分类，`onTime+lateDone=done`、`lateDone+overdueTodo=overdue` 恒等式在全部/本月均成立。
- ✅ 无截止不算逾期：23 条无截止任务全部 `kind=未逾期`，计入 `noDue`、不进入任何 overdue 集合。
- ✅ 多负责人按人各计一次：63/78 条任务有多负责人（最多 15 人）；`people[]` 各行 total 之和 = 334 = 333 个负责人槽位 + 1 条未指派，未重复计数。
- ⚠️ **公式口径细节（数据质量提示，非插件 bug）**：`是否已逾期` 实际 = `ROUND((完成时间或NOW - 截止时间) 天数, 0) > 0`（表字段「逾期时长」公式）。因此它不是严格的「晚于截止时间」：
  - 严格时间戳规则：完成但逾期 40、未完成且逾期 7；日历日规则：33、3；**公式规则：34、7，与公式逐条 0 误差**（插件忠实采用公式，与基线一致）。
  - 4 条 due=今天(11-04) 的全天任务在 23:xx 已被算「未完成且逾期」（公式 round(0.64 天)=1），按日历日尚未逾期；3 条已完成任务的归类与严格时间戳/日历日规则不同。
  - 抽屉「逾期 N 天」用 `floor` 天数，这批今天到期的会显示「逾期 0 天」。README「完成但逾期=完成时间晚于截止时间」的表述不够精确。

## 二、个人维度（API vs 独立重算）

| 人 | total | done | todo | onTime | lateDone | overdueTodo | overdue | overdue[] 集合 | 排序 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 李南锐 | 72 | 63 | 9 | 30 | 33 | 7 | 40 | 与重算 40 个 guid 完全一致 ✅ | due 升序 ✅ |
| 何茵雅 | 11 | 7 | 4 | — | 6 | 4 | 10 | 完全一致 ✅ | 升序 ✅ |
| 徐彤 | 8 | 8 | 0 | — | 7 | 0 | 7 | 完全一致 ✅ | 升序 ✅ |

- `/api/person` 的 `overdue[]` 恰等于「该人 且 kind∈{完成但逾期,未完成且逾期}」的任务集合（按任务 ID 比对，顺序按 due 升序），`todo[]`/`done[]` 排序同样正确；无截止任务从不出现在 overdue。
- `people[]` 共 19 行（18 人 + 未指派），逐行 total/done/todo/onTime/lateDone/overdueTodo/overdue/各项 rate 与我独立重算**全部一致**；`sum(total)=334` 与负责人槽位吻合。
- person 过滤后 `people[]` 仍返回全部 19 行（下拉可继续切人），`company` 保持公司口径，`headline=selected` 且等于该人重算行 ✅。客户端选中人后**只把表格行 filter 成该人**（下拉仍全量），设计自洽，未见「收窄逻辑带偏」。

## 三、边界与接口（26/27 通过）

- ✅ `from`/`to` 只传一个、都不传、传反、非法字符串（`abc`、`2026-13-99`、`2026-11-01x`）均 200 不 500；数字形非法值会被 JS Date 滚动（2026-13-99→2027-04-09）、带尾巴的会被截前 10 位——宽松解析，无崩溃。
- ✅ 不存在的 person：overview `selected=null`、`headline` 回退 company；`/api/person` 200 且 totals=0。
- ✅ `fresh=1` 强制重读；非 fresh 连续两次 `source.readAt` 相同（60s 缓存生效）。服务根、未知路由 404、尾斜杠路由均正确。
- ✅ 响应字段完整（company/headline/people/trend/source/person/overdue/todo/done 及任务行字段）满足 client 渲染。
- ❌ 1 项失败：`people[]` 有 `unassigned`（未指派）行（total=1），但点该行/下拉选「未指派」后 `/api/person?id=unassigned` 返回全 0（overview 里 selected 却是 total=1 的行）→ 抽屉数字与明细为空。见缺陷 C4。

## 四、代码审查与缺陷

### 客户端 client.js
- ✅ locale：50 个 `t()` key 在 ZH/EN（各 58 key）全部存在、EN 无中文残留；hooks 依赖数组完整；Board/Drawer 请求都用 `alive` 闭包防止快速切换时旧响应覆盖新响应；除零位置均已被 `value||0`/服务端守卫覆盖；`sidebar.panellist` id=task-stats order=25、`main` key=task-stats 与 order 一致。
- ❌ **C1（低，可见）** `client.js:410,421` 趋势图 x 轴 `point.label.slice(5) + '月'`：服务端 label 已是「2026年11月」，slice(5) 得「11月」再拼「月」→ 显示 **「11月月」/「6月月」**；且 EN 界面仍显示中文「月月」。改为 `label.slice(5)` 或按 month key 本地化。
- ❌ **C2（低）** `client.js:545` 抽屉里硬编码 `'逾期率 '` 前缀，英文界面漏翻。
- ❌ **C3（低）** `client.js:466-473` 抽屉条目标签：非 done 且非逾期的任务一律显示 `drawer.noDue`（无截止），即使它有未来截止时间（应显示「未完成/进行中」）。建议 `task.due ? t('drawer.todo') : t('drawer.noDue')`。
- ❌ **C4（低，跨端不一致）** `index.js:428-450` `/api/person` 不识别 `unassigned` 伪 id：overview 能选中未指派行（total=1），抽屉却拿不到该任务。建议 handlePerson 对 `id==='unassigned'` 按「无负责人任务」过滤。
- ❌ **C5（中低，性能）** `client.js:602` `'&fresh=' + (tick ? '1' : '0')`：刷新按钮把 tick 加 1 后，**之后所有** preset/人员/日期请求都带 fresh=1，绕过 60s 缓存。实测：cached overview 1–33ms vs fresh=1 overview **6.6–9.7s**（同期直接读 Bitable records 3.1s，飞书接口当时偏慢，但 fresh 路径成本明显）。建议单独维护一次性 force 标志，请求发起后复位。
- ❌ **C6（低，状态不一致）** 选中某人但其在窗口内无任务时：后端 selected=null → headline 回退 company；客户端 `client.js:619-626` 又把表格过滤成空，导致「卡片显示公司数字 + 表格空 + 抽屉 0」，且 `client.js:854` 逾期面板副标题用 `company.*` 而其他 KPI 用 `headline.*`。建议显示该人 0 行/空提示，面板副标题统一用 headline。
- 提示：`client.js:587` 初始排序 `{key:'overdueRate',dir:-1}` 与表头排序 tie-breaker（`b.overdueRate-a.overdueRate`，忽略方向）在极端并列时顺序不直观（很低）。

### 宿主 index.js
- ✅ 只读、无写接口；路由 prefix 不带尾斜杠；60s 缓存 + fresh=1；分页上限 1000/5000；person/window/排序实现正确；rate 计算均有除零守卫；无密钥泄漏。
- 很低优先级：`index.js:432` `/api/person` 不接受 fresh（client 不传，无影响）；`index.js:201` 有 pending 时 force 请求会复用进行中的读（≤1 次读窗口）；`index.js:200` 空表永不命中缓存（会重复读）；`index.js:249-252` 月份 label 中文硬编码（与 C1 联动，EN 漏翻）；`index.js:375` daysOverdue 用 floor 与公式 round 口径略有出入（见口径提示）。

## 五、未验证点
- 浏览器内实际渲染/侧边栏点击/深浅色/图表外观：Client `Slots.listSubTree` 多次 10s 超时（页面未连接）、`GET /` 未带会话 401 → 仅做了静态核对与 `node --check`，**视觉未验**。
- 主题 token 的实际渲染、EN 界面观感（仅静态 locale 审计）。
- 台账持续被其他任务写入，以上数字均为 2026-11-04 23:1x–23:4x 的时点值；后续数字会随同步继续变化。

## 六、产物与清理
- `tests/` 新增：`recompute.py`（原始记录重算/字段 dump）、`verify.py`（50 项独立比对，0 失败）、`edges.py`（27 项边界，1 项已知缺陷 C4）、`drift.py`（基线快照复现 + live 漂移解释，5 项全过）、`locale-audit.mjs`（locale/硬编码文案审计）。
- 证据 JSON：`_verify-report.json`、`_edges-report.json`、`_drift-report.json`、`_locale-report.json`；基线快照 `_records.json`（77 条，供 drift.py 复现）。
- 已删除原始大文件 `_records-live.json`、`_fields.json`；未改插件源码；未写/删多维表格记录；未发飞书消息；未重启 DSH；未动 bot 进程。

---

# 第二轮复验（task-7：C1–C6 修复）

- 结论：**C2/C3/C4/C5/C6 全部修复并验证通过；C1 仍未修好**（zh 仍显示「11月月」，EN 仍带中文「月」）→ 需修（一行改动），其余可交付。
- 数字未变：company 全部 **78/69/9/35/34/7、52.6%**，本月 **10/3/7/3/0/6、60.0%**，recordCount=78 —— 与上一轮逐项一致（`recheck-fixes.py` 19 项数字断言全 PASS；verify.py 50/50 仍全过；edges.py 27/27，C4 修复后此前的 unassigned 失败项已通过）。

## 修复项验证
| 项 | 结果 | 证据 |
| --- | --- | --- |
| C4 | ✅ | `GET /api/person?id=unassigned` → totals total=1 done=1；person 行与 overview 选中行逐字段相等；done[] 含 1 条任务（fd6f8220…） |
| C5 | ✅ | 静态：`forceRef` 仅 refresh/retry 置 true、overview effect 发请求后复位、fresh= 只读 forceRef、deps 含 tick；运行：refresh(fresh=1) readAt 变化且耗时 **4075ms**，随后切人/改日期 readAt 不变、**1.3ms/1.2ms**（命中 60s 缓存） |
| C6 | ✅ | API 空窗口（2026-06）：selected=null、people=0、headline=company；非空窗口（2026-10-09，2 人，徐彤不在其中）：person=徐彤 → selected=null、people 仍返回 2 人、headline=company。静态：fallback effect `[data, personId]` 发现选中人不在 people[] 时 `setPersonId('')`，personId 清空后 effect 早退，无循环；overview/Drawer 均有 alive 竞态保护 |
| C2 | ✅ | `drawer.overdueRate` 中英文 key 都存在且被使用（client.js:553），硬编码中文已移除（locale 审计 hardcodedCjk=[]） |
| C3 | ✅ | `task.dueText ? t('status.doing') : t('drawer.noDue')`，`status.doing` 中英 key 存在（进行中/In progress） |
| C1 | ❌ 仍未修好 | 见下 |

### C1 仍未修好（唯一剩余缺陷，低，可见）
- 现状：`index.js:249-252` 的 `monthLabel` 仍返回「2026年11月」（带尾「月」）；`client.js:416,427` 改为 `point.label.slice(5) + t('unit.monthSuffix')` → slice(5) 得「11月」，再加 zh 后缀「月」= **「11月月」**；EN 后缀为 '' → **「11月」**，中文「月」仍在英文界面。
- 证据：`_recheck-report.json` 的 `data.c1`：6 个月份 serverLabel 均带尾月，zhRendered 全部 `x月月`、enRendered 全部 `x月`；`locale-audit.mjs` 同样给出 `zhRendered:"11月月"、"c1Bug":true`。
- 建议二选一（改完 C1 即全绿）：
  1. 服务端 `monthLabel` 去掉尾「月」：`return year + '年' + Number(month)`（现 client 逻辑即正确：zh「11月」/ en「11」）；或
  2. 客户端两处改为 `point.label.slice(5).replace(/月$/, '') + t('unit.monthSuffix')`。
- 复跑 `tests/locale-audit.mjs` 或 `tests/recheck-fixes.py` 的 C1 断言即可确认。

## 新代码静态复查（useRef / useEffect）
- ✅ C5 的 `forceRef` 用法正确：ref 变更不触发渲染；设置发生在点击处理器、读取发生在 effect（同一次 commit 内），effect 发请求后立即复位；deps `[from,to,personId,tick]` 完整，未引入无限渲染。
- ✅ C6 fallback effect deps `[data, personId]`：仅当「选中人存在但不在 people[]」时清空 personId；清空后 effect 早退，不会循环；会触发一次空 person 的缓存命中请求，代价 ~1ms。
- 残余低风险（非本次修复引入）：若在 fresh 刷新请求返回**之前**立即切人/改日期，alive 保护会丢弃 fresh 响应，而新请求命中的是刷新前的旧缓存，面板可能短暂显示旧数据直到下一次交互/刷新。正常「等刷新完成再切」不受影响。
- 很低：`client.js:669` `isEmpty` 变量已计算但未使用（死代码，非本次引入）。

## 未验证点
- 浏览器内实际渲染/侧边栏/深浅色仍无法验（Client Slots inspect 10s 超时、`GET /` 401）；C1 为静态字符串推导（服务端 label 与客户端拼接均由源码/接口输出直接验证，确定性高）。
- 未重跑整表独立重算（按任务要求只确认数字前后一致：已确认 78 条 API 数字与上轮完全一致，且 verify.py 仍对 live 表逐项通过）。

## 产物
- 新增 `tests/recheck-fixes.py`（49 项：数字不变 19、C4 4、C6 6、C5 7、静态/其余 13；当前唯一失败为 C1）、更新 `_recheck-report.json`、`_locale-report.json`。
- 未改 index.js/client.js；未写/删多维表格记录；未发飞书消息；未重启 DSH；未动 bot 进程。

---

# 第三轮复验（task-8：C1 最终确认）——全绿

- `index.js:249-252 monthLabel` 已改为 `year + '年' + Number(month)`（不带尾「月」），客户端 `slice(5) + t('unit.monthSuffix')`。
- **API 实际 trend labels**：`2026年6, 2026年7, …, 2026年11`（无尾月）✅
- **渲染结果**（`locale-audit.mjs` 已改为直接拉真实 API labels 计算）：zh `6月…11月`、en `6…11`，无「月月」、EN 无中文，`C1-GREEN=true` ✅
- 断言复跑：
  - `tests/recheck-fixes.py`：**49/49 PASS**（0 失败，C1 断言转绿；含 C4/C5/C6 与 19 项数字不变断言）
  - `tests/locale-audit.mjs`：used=53、ZH/EN 各 61 key、无缺失、hardcodedCjk=[]、C1-GREEN=true
  - `tests/verify.py`：**50/50 PASS**（company 全部 78/69/9/35/34/7/52.6%，本月 10/3/7/3/0/6/60.0%，recordCount=78，均与修复前一致）
- 结论：**全绿，可交付**。唯一仍未验证的仍是浏览器内实际渲染/侧边栏视觉效果（Client Slots inspect 超时，`GET /` 401）。

---

# 第四轮复验（task-9：多人任务按人归属口径）——可交付

- 方法：新增 `tests/attribution.py`，用 bot `.venv` 直接读台账（`任务完成状态/是否已逾期/任务已完成人员/负责人/任务完成方式`），独立实现 `selfDone = 任务已完成 or 本人在「任务已完成人员」`、`ownDone`、`ownOverdue`；对比 `/api/overview` 的 people[]（19 行）与 `/api/person`（19 人，含未指派）；覆盖边界；`tests/locale-audit.mjs` 复查新 locale 键。
- 结果：**35/35 断言 PASS；company 任务级基线不变；可交付**。剩余均为低优先展示/文档问题。

## 1. 数字基线（任务级，未变）
| 范围 | total | done | todo | onTime | lateDone | overdueTodo | overdue | overdueRate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 全部（API=独立重算） | 78 | 69 | 9 | 35 | 34 | 7 | 41 | 52.6% |
| 2026-11 | 10 | 3 | 7 | 3 | 0 | 6 | 6 | 60.0% |

（另比对了 noDue 23/1 等共 17 个任务级字段，全部与上一轮一致；recordCount=78。）

## 2. 口径验证
- 台账分布：**会签任务 46 / 或签任务 32**；未完成任务中「部分人已勾完成」的有 8 条（按 finishers<owners 含已完成任务口径 9 条）。**或签已完成任务的「已完成人员」= 全部负责人（0 条异常）**，与背景描述一致。
- **people[] 19 行与独立重算逐人全字段一致**：total / done(任务级) / ownDone / ownOverdue / overdue(任务级) / ownDoneRate / ownOverdueRate 全部 MATCH。
- Lead 引用的 6 人全部 MATCH：李南锐 **72/64/7**、何茵雅 **11/7/4**、黄韦 **20/20/0**、岑昊桓 **14/11/3**、李勉 **14/11/3**、何思漫 **23/22/1**（total/ownDone/ownOverdue）。
- 抽样表（API 与独立重算一致）：

| 人 | total | done(任务级) | ownDone | ownOverdue | taskOverdue | ownDoneRate | ownOverdueRate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 李南锐 | 72 | 63 | 64 | 7 | 40 | 88.9% | 9.7% |
| 陈佳彤 | 32 | 31 | 32 | 0 | 15 | 100% | 0% |
| 何思漫 | 23 | 16 | 22 | 1 | 17 | 95.7% | 4.3% |
| 付怡萱 | 21 | 15 | 20 | 1 | 16 | 95.2% | 4.8% |
| 黄韦 | 20 | 14 | 20 | 0 | 16 | 100% | 0% |
| 邓梓昕 | 20 | 15 | 17 | 1 | 15 | 85.0% | 5.0% |
| 程悦 | 19 | 15 | 19 | 0 | 14 | 100% | 0% |
| 冯诗媛 | 19 | 15 | 17 | 0 | 14 | 89.5% | 0% |
| 岑昊桓 | 14 | 11 | 11 | 3 | 12 | 78.6% | 21.4% |
| 曾心柔 | 14 | 11 | 12 | 2 | 12 | 85.7% | 14.3% |
| 李勉 | 14 | 11 | 11 | 3 | 12 | 78.6% | 21.4% |
| 何茵雅 | 11 | 7 | 7 | 4 | 10 | 63.6% | 36.4% |
| 未指派 | 1 | 1 | 1 | 0 | 0 | 100% | 0% |

## 3. /api/person（全部 19 人逐一比对通过）
- 李南锐：total=72、ownDone=64、ownOverdue=7；**overdue[] 恰好 7 条**（=「该人未完成且任务逾期」集合，按 due 升序）；**overdueOthers[] 33 条**（= 逾期且本人已完成）；7+33=40 与任务级 overdue 一致；两数组**无交集、并集=该人任务级逾期集合**；`totals.myOverdue=7`、`ownDone=64`。
- 其余 18 人（含未指派）同样：overdue[]/overdueOthers[] 长度与集合、person 字段、totals 全部一致；`ownDone+ownOverdue<=total` 恒成立；ownOverdue 只出现在 task.overdue 任务上（由分区并集等值保证）。
- 边界：`id=unassigned` → total=1/ownDone=1/ownOverdue=0，与 overview 的未指派行一致；空窗口（person+2026-06）→ selected=null、people=[]、person 全 0；`from` 单边/`to` 单边/反向窗口均与独立重算一致且不 500。
- overview 选中人时 `selected=headline` 且带 ownDone/ownOverdue/ownDoneRate/ownOverdueRate。

## 4. 客户端静态审查
- locale：61 个 `t()` key 在 ZH/EN（各 73 key）**全部存在、无缺失**；新增 `card.ownDoneRate / card.ownOverdueSub / col.ownDone / col.ownTodo / col.myOverdue / drawer.myOverdue / drawer.overdueOthers / mode.countersign / mode.orsign / hint.modeRule / hint.othersDone / hint.missing` 均在两侧字典。hardcodedCjk 仅 `'会签任务'/'或签任务'` 两处数据值比较（非展示文案），可接受。
- 表格列顺序（total/done/ownDone/ownOverdue/ownOverdueRate/ownDoneRate/overdue）与数据字段一致；选中人时卡片 1/4 切到 own 口径；会签/或签标签映射正确（台账值 `会签任务`/`或签任务`）；抽屉新增 myOverdue/overdueOthers 两组，每条任务显示会签/或签 + x/y 人已完成 + 未完成名单。

## 5. 缺陷（低，均不阻塞）
- **D1 抽屉个人数字与任务级分组不一致 + 重复展示**：李南锐抽屉 mini 显示「本人完成 64 / 本人未完成 8」，但分组用任务级「已完成 63 / 未完成 9」；`overdueOthers` 的 33 条（均为完成但逾期任务）同时出现在「已完成」组，同一任务渲染两次。建议服务端补 ownTodo/ownDone 列表供分组用，或组标题明确写“任务级”。（index.js:475-476；client.js:593-597、613-616）
- **D2 选中人时右侧「逾期」面板副标题仍用 company 数字**（client.js:930），同屏 KPI 列表用 headline 任务级逾期 40，而顶部卡用 ownOverdue 7 —— 三个口径并存易误读。建议副标题随 selected 切换并标注「任务级/本人口径」。
- **D3 卡片 2/3 选中人时仍任务级**：总任务卡副文案、按时完成卡使用 headline.done/todo/onTime（client.js:885、893），与“卡片切换本人口径”部分不符（当前无 ownOnTime 字段）。
- **D4 表头文案**：最后一列 `t('col.overdue')`=「逾期次数」，建议按新语义改「任务级逾期」；own 的两列 rate 建议标注「本人」。另初始排序 key 仍是隐藏的任务级 `overdueRate`（client.js:991 附近 sort 初值），首屏排名不是按展示中的 own 指标。
- **D5 未完成名单按姓名匹配**（client.js:516-520）：当前数据无重名、finishers⊆owners、名称/ID 0 不一致，故无实际错误；建议改按 id 以防重名/改名。
- **D6 API 小噪声**：`totals.overdue` 仍是任务级而 `overdue[]` 是 myOverdue（同名不同义）；`overdueOthers` 未按 due 排序；company/trend bucket 的 own* 恒 0 但随 withRates 输出 own 率（响应噪声，无展示影响）。
- **D7 README 旧节未同步**：顶部「看什么」（第 9-10 行仍是三组明细）与「口径」表第 22 行仍是旧个人逾期率定义；新增第 27-44 节正确。
- **D8 视觉风险（未验）**：表格增至 9 列，`.dsh-ts-tablewrap{overflow:hidden}` + nowrap，窄面板可能裁右侧列。

## 6. 未验证点
- 浏览器内实际渲染/侧边栏/深浅色、窄屏与 EN 布局、表格宽度：Client Slots inspect 仍 10s 超时、`GET /` 401，仅静态核对 + `node --check`。
- 旧 `tests/verify.py` 的 person 断言基于旧口径（任务级 overdue），已被 `tests/attribution.py` 取代；company 断言两边一致。

## 7. 产物
- 新增 `tests/attribution.py`（35 项断言，0 失败）与 `_attribution-report.json`；`tests/locale-audit.mjs` 复核通过。
- 未改 index.js/client.js/README；未写/删多维表格记录；未发飞书消息；未重启 DSH；未动 bot 进程。

---

# 第五轮复验（task-10：四组互斥口径收口）——可交付

- `tests/attribution.py` 已按新字段更新：**52/52 断言 PASS（0 失败）**；`tests/edges.py` 27/27、`locale-audit.mjs` 无缺失、`node --check` 通过。
- **company 任务级基线未变**：全部 **78/69/9/35/34/7/41、52.6%**；2026-11 **10/3/7/3/0/6/6、60.0%**（含 noDue 23/1 等 17 项断言）。

## 四组互斥口径（19 人逐人验证通过）
- `/api/person` 四组：`overdue`=我未完成且逾期、`open`=我未完成未逾期、`overdueOthers`=逾期但我已完成、`done`=我已完成的（未逾期）。
- 19 人（含未指派）逐人断言：四组**两两互斥**、**并集=该人全部任务**、四组长度和=total、`overdue` 与 `open` 按 due 升序；`totals` 键恰好为 `{total, ownDone, myOverdue, myOpen, taskOverdue, taskDone}`，**旧 `todo` 字段已消失**；`ownDone = overdueOthers+done`、`myOverdue+myOpen = total-ownDone` 恒成立。
- 抽查（API 与独立重算一致）：
  | 人 | total | ownDone | myOverdue | myOpen | taskOverdue | taskDone | 四组 overdue/open/others/done |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | 李南锐 | 72 | 64 | 7 | 1 | 40 | 63 | **7 / 1 / 33 / 31**（和=72，33+31=64） |
  | 何茵雅 | 11 | 7 | 4 | 0 | 10 | 7 | **4 / 0 / 6 / 1**（和=11，6+1=7） |
  | 黄韦 | 20 | 20 | 0 | 0 | 16 | 14 | **0 / 0 / 16 / 4**（和=20，16+4=20） |
- Lead 给的李南锐 totals 72/64/7/1/40/63 已单独断言通过；unassigned（total=1/ownDone=1/myOverdue=0）、空窗口、from/to 单边、反向窗口均通过。

## 客户端/文档静态项（D1/D2/D4/D7/D8）
- **D1 修复**：抽屉 mini 与四组同为本人口径（mini 本人完成/本人未完成/我的逾期 = done+overdueOthers / open+overdue / overdue）；四组互斥无重复。**无 `data.todo`/`totals.todo` 残留**，客户端使用 `data.open`。
- **D2 修复**：右侧逾期面板副标题改用 `headline.overdueTodo/lateDone`（client.js:940），不再引用 company。
- **D4 修复**：表头改「任务级逾期 / 逾期率（本人）/完成率（本人）」；默认排序改 `ownOverdueRate`。
- **D8 修复**：`.dsh-ts-tablewrap{overflow-x:auto}` + `.dsh-ts-table{min-width:860px}`，窄栏横向滚动。
- **D7 修复**：README「看什么/口径」已重写，含四组个人口径与任务级/个人级区分。
- locale：61 个 `t()` key 在 ZH/EN（各 78）全部存在、无缺失；`drawer.myOpen/drawer.doneByMe/col.taskOverdue/col.overdueRateSelf/col.doneRateSelf` 均双语；hardcodedCjk 仅 `'会签任务'/'或签任务'` 数据值比较（可接受）；C1-GREEN=true。

## 残余（很低，不阻塞）
- `overdueOthers`/`done` 两组未按 due 排序（overdue/open 已排序），客户端分组顺序=服务端数组顺序。
- 四个组改造后 `drawer.todo` 等旧 locale key 已无引用（死键，无害）；company/trend bucket 仍输出恒 0 的 own* 字段（响应噪声）。
- 浏览器内实际渲染/窄屏横向滚动/EN 布局仍未验（Client Slots inspect 10s 超时、`GET /` 401）。

**结论：可交付。**
