# 把 DeepSeek 接进飞书

一个可以在飞书里**单聊 / 群里 @ 就能对话**的 DeepSeek 机器人。走飞书**长连接**，不需要公网 IP、不需要内网穿透、不需要服务器，本机跑起来就能用。

---

## 0. 先选路线（别一上来就写代码）

| 方案 | 能做什么 | 要公网地址 | 适合谁 |
| --- | --- | --- | --- |
| **① 自建应用 + 长连接**（本项目） | 机器人对话、多轮上下文、群里 @ | 不需要 | 大多数情况，推荐 |
| ② 自建应用 + HTTP 回调 | 同上 | 需要 HTTPS 公网域名 | 已有服务器 / 要长期托管 |
| ③ 群自定义机器人 Webhook | 单向推送：日报、告警、定时播报 | 不需要 | 只要"推消息"，不需要对话 |
| ④ 飞书多维表格 / 智能伙伴 Aily | 表格里一列调模型批量处理 | 不需要 | 表格数据处理 |

下面主要讲 ①，第 6 节给 ③ 的最小脚本。

---

## 1. 飞书后台配置（约 5 分钟）

打开 <https://open.feishu.cn/> → 开发者后台 → 创建**企业自建应用**。

**① 拿凭证**
`凭证与基础信息` → 记下 `App ID` 和 `App Secret`。

**② 加机器人能力**
`添加应用能力` → 添加 **机器人**。

**③ 开权限**
`权限管理` → 搜索并开通（名字以控制台实际为准）：

- `im:message` — 获取与发送单聊、群组消息
- `im:message.p2p_msg:readonly` — 读取用户发给机器人的单聊消息
- `im:message.group_at_msg:readonly` — 接收群聊中 @ 机器人的消息
- `im:message:send_as_bot` — 以应用身份发消息

**④ 配事件（关键一步）**
`事件与回调` → `事件配置` → 订阅方式选 **使用长连接接收事件** → 添加事件 **接收消息 `im.message.receive_v1`**。

> 选了长连接就不用填回调地址，这是它最大的好处：本机、内网、家里宽带都能跑。

**⑤ 发布**
`版本管理与发布` → 创建版本 → 申请发布。你是管理员就直接通过；不是的话让管理员批一下。**不发布，机器人不生效。**

**⑥ 使用**
- 单聊：飞书搜索应用名 → 发消息
- 群聊：群里 `设置` → `群机器人` → 添加你的应用，然后 **@它** 提问

---

## 2. 本地跑起来

```powershell
cd D:\deepseek工作\feishu-deepseek-bot

# 依赖（本机 .venv 已装好，换机器才需要跑这两行）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 配置
copy .env.example .env
notepad .env      # 填 FEISHU_APP_ID / FEISHU_APP_SECRET / DEEPSEEK_API_KEY

# 先离线自测一遍（不联网、不用密钥，验证代码/依赖没问题）
.\.venv\Scripts\python.exe smoke_test.py

# 启动
.\.venv\Scripts\python.exe main.py
```

依赖已经装好（`.venv` 里是 lark-oapi 1.7.5 + openai 3.42.1），换机器再执行一次 `pip install -r requirements.txt` 即可。
也可以直接双击 `启动机器人.bat`。

看到 `[ws] 连接成功` 就可以去飞书里 @ 它了。Ctrl+C 退出，断线会自动重连。

`.env` 里最少填这三个：

```ini
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=xxx
DEEPSEEK_API_KEY=sk-xxx
```

---

## 3. 代码结构

```
feishu-deepseek-bot/
├─ main.py            # 入口：建长连接
├─ bot.py             # 飞书侧：收事件、去重、@判断、回复、分段
├─ llm.py             # DeepSeek 侧：OpenAI SDK + 按会话的上下文
├─ config.py          # .env -> 配置对象
├─ push_to_group.py   # 方案③：只推送到群，不对话
├─ smoke_test.py      # 离线自测：假事件 + 假模型跑通全链路
└─ requirements.txt
```

数据流：

```
飞书用户发消息
   └─> 长连接推送 im.message.receive_v1
        └─> bot.py 立刻解析 + 入队 + 返回（<3 秒）
             └─> 后台线程调 DeepSeek（deepseek-flash）
                  └─> 消息卡片回复到原会话
```

## 4. 几个容易踩的坑（代码里已经处理）

**1）3 秒超时重推**
飞书要求事件回调 3 秒内响应，否则重推同一条消息。而模型一次要 5~30 秒。
所以 `bot.py` 的回调只做解析和入队，模型调用放在后台线程，回调立即返回。

**2）重复回复**
重推会导致同一 `message_id` 进来两次。用一张去重表挡掉。

**3）群里不 @ 也回复**
群消息默认只处理 `mentions` 里含机器人的。想让它听见所有消息，把 `GROUP_REPLY_WITHOUT_MENTION=1`（慎用，会刷屏）。

**4）上下文串台**
会话 key 用 `chat_id`：单聊一个会话，每个群一个会话。发 `/reset` 清空。

**5）群话题（Thread）里回复跑到外面**
带了 `thread_id` 的消息，回复时加 `reply_in_thread=True` 才能留在话题里。

**6）长回答被截断**
飞书单条消息有长度限制，`split_text()` 按段落切分，第一条用引用回复，后面几条按普通消息发。

---

## 5. DeepSeek 侧怎么配

DeepSeek 是 **OpenAI 兼容协议**，所以整个接入就是换个 `base_url`：

```python
from openai import OpenAI
client = OpenAI(api_key="sk-xxx", base_url="https://api.deepseek.com")
client.chat.completions.create(
    model="deepseek-flash",
    messages=[{"role": "user", "content": "你好"}],
)
```

常用参数（`.env` 里都能改）：

| 变量 | 说明 |
| --- | --- |
| `DEEPSEEK_MODEL` | `deepseek-flash`（快、便宜，默认）；`deepseek-v4-pro`（更强） |
| `DEEPSEEK_TEMPERATURE` | 事实问答调到 `0.2~0.3`，创意写作用 `0.8~1.0` |
| `DEEPSEEK_MAX_TOKENS` | 单次回复上限 |
| `DEEPSEEK_EXTRA_BODY` | 透传参数，如 `{"thinking": {"type": "enabled"}}` |
| `SYSTEM_PROMPT` | 人设，比如"你是公司制度问答助手" |

> 模型名以 <https://api-docs.deepseek.com/zh-cn/> 当前文档为准；旧名（`deepseek-chat` 等）可能仍可用但建议用新名。

---

## 6. 只要"推送"不要"对话"：群自定义机器人

群里 `设置` → `群机器人` → `添加机器人` → **自定义机器人** → 复制 Webhook。

```powershell
# .env 追加
# FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/xxxx
# FEISHU_WEBHOOK_SECRET=（开了签名校验才填）

.\.venv\Scripts\python.exe push_to_group.py "帮我用三句话总结本周重点"
```

适合配 Windows 计划任务做日报 / 监控播报。注意它**只能发不能收**。

---

## 8. 让机器人能真的读写多维表格（工具调用）

光有模型只会聊天。要它「查表、统计、改记录」，得给它挂 **function calling**。项目里已经做好了：

```
feishu_api.py   # tenant_access_token + 多维表格 API
tools.py        # 工具的 schema 和分发
analysis.py     # 任务完成度统计（在代码里算，比让模型数更准）
```

**可用的工具**

| 工具 | 作用 |
| --- | --- |
| `list_tables` | 列出 base 里的表，拿 `table_id` |
| `list_fields` | 看字段名和类型（改数据前必须先看） |
| `list_records` | 读记录，可用 `field_names` 只取需要的列 |
| `analyze_task_completion` | 直接算出逾期未完成 / 超期完成 / 每人负责数 |
| `update_record` | 改一条记录（默认被只读模式挡住） |

**要开的三样**

1. 权限：开放平台开 `bitable:app`（读写多维表格），然后**重新发布版本**
2. 表权限：打开那张多维表格 → 右上角 `···` → **添加文档应用** → 选你的应用 → 给「可编辑」
3. 配置：

```ini
BITABLE_APP_TOKEN=FpPXbPlBMaEAFnsCgxecpwUNn1c   # 链接里 /base/ 后面那段
BITABLE_WRITE=0        # 先只读，确认分析没问题再改 1
```

**为什么统计要放在代码里**

76 条记录全塞给模型，既费 token 又容易数错人。`analyze_task_completion` 在本地算完，只把结论给模型：

- 逾期未完成 = 已过截止时间 且 任务完成状态 = 否
- 超期完成 = 完成日期晚于截止日期（按天比，同一天算按时）
- 未完成的人 = 负责人 − 任务已完成人员
- 同时输出**表内公式口径**的计数，两边不一致时如实说明，不硬选一个

**关于写操作**

`BITABLE_WRITE=0` 时模型调用 `update_record` 会被拦下，并被告知"先列清单给用户确认"。这是故意的：模型不该在没确认的情况下批量改生产数据。确认后再改成 `1`，每次修改都会写进 `logs\bot.log`。

---

## 9. 部署成常驻进程

机器人得比你的终端活得久，否则关掉窗口就收不到消息了。

```powershell
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
```

会注册计划任务 `FeishuDeepSeekBot`：登录自启、崩了 1 分钟内重启、无限次。

```powershell
.\bot.ps1 status     # 看状态
.\bot.ps1 log        # 看最后 40 行日志
.\bot.ps1 stop       # 停
.\bot.ps1 start      # 起
```

日志在 `logs\bot.log`，每天切一个留 7 天。

---

## 10. 排错

| 现象 | 原因 / 处理 |
| --- | --- |
| 启动就报 `缺少环境变量` | `.env` 没建或没填，注意文件名不是 `.env.txt` |
| 日志刷 `code=99991663` | App ID / Secret 不对，或不是同一个应用 |
| 长连接建不起来 | 事件订阅没切到"长连接"，或事件 `im.message.receive_v1` 没加 |
| 发消息没反应，日志也没事件 | 应用**没发布**；群里没 @；群里没把机器人加进去 |
| 回复 `code=230002`/权限类报错 | 权限没开全或开了没重新发布版本 |
| 回复两遍 | 模型太慢超过 3 秒 + 去重没生效，检查是否多开了进程 |
| 回复是空白卡片 | 卡片 JSON 被拒，代码会自动降级成纯文本，看日志确认 |
| `ModuleNotFoundError: lark_oapi` | 用 `.venv\Scripts\python.exe` 跑，别用系统 python |

---

## 8. 想再进一步

- **流式打字机效果**：飞书卡片支持 CardKit 流式更新，把 DeepSeek 的 `stream=True` 增量打到同一张卡片上。改动集中在 `_push_answer`。
- **函数调用 / 查内部系统**：给 DeepSeek 挂 `tools`，在 `llm.py` 里加一个工具执行循环。飞书的 `bitable`、`task`、`contact` 接口都可以做成工具。
- **卡片交互按钮**（确认 / 重答）：发 `interactive` 卡片，订阅 `card.action.trigger` 事件。
- **接自己的文档**：先检索再塞进 `messages`，即 RAG。
