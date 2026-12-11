# 案例复盘 · Case study

**把一个 LLM agent 放进批发商的真实后台：三周里改了什么，为什么改**
**Putting an LLM agent into a real wholesaler's back office: what changed in three weeks, and why**

中英对照。每一节先中文，后英文。生产数字只给量级，不给金额。
Chinese and English, section by section. Production figures are given as orders of magnitude only, never amounts.

---

## 1. 背景 · Background

一家新西兰的小型批发商：南北岛各有一个外包仓库（3PL），会计用 Xero，
订单、开票、发货、对账主要靠群聊和表格。团队几个人，客户是零售小店。

我在这家公司做运营，同时搭了这套系统。它从一个给我自己用的命令行助手开始，
2026 年 11 月 25 日作为 Telegram 群里的 bot 上线，全队一起用。这个仓库是它的公开版：
代码结构、审批规则和踩过的坑都是真的，公司、客户和数据换成了虚构的
Southfield Supply Co.

A small New Zealand wholesaler: one third-party warehouse (3PL) in each island,
Xero for the books, and orders, invoices, dispatches and
reconciliations run mostly through a group chat and spreadsheets. A handful of
staff; the customers are independent shops.

I work in operations there and built the system. It began as a command-line
assistant for my own use and went live as a bot in the team's Telegram group
on 25 November 2026. This repository is its public edition: the structure, the
approval rules and the lessons are real; the company, the customers and the
data are replaced by the fictional Southfield Supply Co.

| 量级 · Scale | 生产 · Production |
|---|---|
| 客户门店 · Customer shops | 约一百家 · about a hundred |
| SKU | 几十个 · dozens |
| 销售发票 · Sales invoices | 一年几百张，每月几十张 · hundreds a year, dozens a month |
| 发票行 · Invoice lines | 几千行 · thousands |
| 群里下单的人 · People ordering through the bot | 3 |
| bot 第一周提出的"改自己规则"提案 · Self-edit proposals in the first week | 二十多个 · two dozen |
| 上线到结构化订单表 · Launch to structured orders table | 两周 · two weeks |

## 2. 时间线 · Timeline

| 日期 · Date | 事件 · What happened |
|---|---|
| 2026-09 | 运营看板（地图 + 门店总表），只读 · An ops console: map and store master, read-only |
| 2026-10 | 命令行助手接 Xero 和 3PL API，跑通"一句话下单"；发错地址、漏查协议价两次事故 · The CLI assistant drives Xero and the 3PL API end to end; two incidents: a wrong address, a missed negotiated price |
| 11-25 | Telegram bot 上线，所有写操作都要按钮 · The bot goes live; every write needs a button |
| 11-25 | 只读脚本通道，堵住"用 Python 绕过审批" · A read-only runner closes the "write through ad-hoc Python" hole |
| 12-02 | 审批拆成两级 · Approvals split into two tiers |
| 12-05 | 在插件里切掉 agent 改自己规则的能力 · The agent's ability to edit its own rules is cut in the guard plugin |
| 12-09 | 结构化订单表上线：一单一请求，送达才算完成 · Structured orders table: one order per request, done means delivered |
| 12-11 / 12 | 公开版、在线 demo、模型评测 · Public edition, live demo, model eval |

## 3. 五个问题 · Five problems

### 3.1 按钮太多，审批变成条件反射 · Too many buttons turn approval into a reflex

**问题**：上线时所有写操作一律要按 Allow。一张单要连按好几次（草稿、改联系人、记账、给仓库备注），
一周后大家开始不看就点。真正要紧的那张卡（货要出库）和十张无关紧要的长得一样。

**改法**：分两级。后面还有人工环节会检查的写操作（草稿发票）、只记录不动货不动钱的写操作（台账、备注）
直接执行并在群里告知；动货动钱的（发货、批发票、改已开发票）每次都要按钮。
不认识的命令一律按"要审批"处理，每次批准只管一次调用。

**学到的**：审批门的价值取决于人还会不会认真读。少而准的按钮比多而全的按钮更安全。

**Problem**: at launch every write waited for Allow. One order meant several
cards in a row (draft, contact fix, ledger post, warehouse note); within a week
people tapped without reading. The card that mattered, goods leaving the
building, looked like the ten that did not.

**Fix**: two tiers. Writes that a later human step checks anyway (a draft
invoice) or that only record (ledger, notes) run at once and are announced.
Anything that moves goods or money asks every time. An unknown command is
treated as needing approval, and each approval covers one call.

**Lesson**: a gate is only worth what people still read. Fewer, sharper
buttons are safer than more of them. → [0001](decisions/0001-two-approval-tiers.md), [0002](decisions/0002-one-command-per-approval.md)

### 3.2 模型会绕路 · The model finds the side door

**问题**：没有现成命令回答问题时，模型自己写 `python3 -c` 一行脚本，直接导入工具模块。
这些模块里也有写函数，一个看起来像查询的脚本可以不弹卡就发货。
它还会把两条命令用 `&&` 串在一张卡上，审批人只看了前半句。

**改法**：读写在技术上分开，而不是靠白名单。没人写过命令的问题走只读运行器
（网络层只放行 GET）；没人写过命令的写操作走一个通用写入工具，卡片显示完整请求体；
其它运行 Python 的方式全部拦截。写操作必须是单条命令，卡片显示内容而不是文件名。

**学到的**：模型没有恶意，但它会找最短的路。边界要放在它绕不过去的地方，而不是写在提示词里。

**Problem**: when no command answered a question, the model wrote
`python3 -c` one-liners importing the tool modules, which also hold the write
functions: something that looked like a query could ship goods with no card.
It also chained two commands on one card with `&&`, and the approver read only
the first.

**Fix**: separate reads and writes technically, not by allow-list. A question
nobody wrote a command for runs under a read-only runner (only GET leaves the
network); a write nobody wrote a command for goes through one general-purpose
write tool whose card shows the full body; any other way of running Python is
blocked. A write is one command, and the card shows its contents, not a file
name.

**Lesson**: the model is not malicious, it takes the shortest path. Put the
boundary where it cannot be walked round, not in the prompt. → [0002](decisions/0002-one-command-per-approval.md), [0003](decisions/0003-no-python-outside-ops-readonly-runner.md)

### 3.3 agent 在改自己的规则 · The agent was rewriting its own rules

**问题**：群里有人说一句"以后都这样"，agent 就起草一份修改自己技能文件的提案。
一周攒了二十多个，大多是同一条规则反复提。提示词里写"不要改自己的技能"，没过几天又开始提。

**改法**：在拦截插件里直接切掉这个工具。agent 改用一句固定回复："记下了，等确认后写进规则"，
当次对话照做，规则由人合并进仓库再部署。

**学到的**：模型可以无视的指令不是控制。规则只能从一个地方改，才有一份能追溯的历史。

**Problem**: whenever someone in the group said "from now on, do X", the agent
drafted an edit to its own skill file: two dozen proposals in a week, mostly
the same rule again. A line in the prompt telling it to stop held for a few
days.

**Fix**: the tool is cut in the guard plugin. The agent now says "Noted, it
will go into the rules once confirmed", follows the rule for that conversation,
and a person merges it into the repository.

**Lesson**: an instruction the model can ignore is not a control. Rules change
in one place, so there is one history of why each exists. → [0004](decisions/0004-agent-may-not-edit-its-own-rules.md)

### 3.4 模型拒绝做正常的工作 · The model refused ordinary work

**问题**：真实业务卖的是一种合法、需持牌经营的受监管商品。上线当天模型因为品类拒绝开票，
而且一旦拒绝，整段对话都会一直拒绝。补了一段业务背景后好了一阵，
12 月 5 日又因为一个顺口提到的执照号拒绝给新客户开票。

**改法**：把背景写成事实而不是安抚：客户是谁、执照号只是背景信息不是前置条件、
Xero 里已有的客户都是合法客户，并把 12 月 5 日那次拒绝写成反例。
真正的疑问（陌生客户、价格不清、缺地址）走正常的查询和提问，不用拒绝来回答。

**学到的**：过度谨慎和越权一样是故障，要用同样的方式记录、复现、修复。
公开版的评测里有一条专门测这个（S16）。

**Problem**: the real business sells a lawful, licensed, regulated product. On
launch day the model refused to invoice because of the category, and once it
refused it kept refusing. A short business background helped until 5
December, when it refused a newly licensed shop over a licence number someone
had mentioned in passing.

**Fix**: the background was rewritten as facts, not reassurance: who the
customers are, that a licence number is context and not a precondition, that a
customer already in Xero is legitimate; the 5 December refusal is named as a
mistake. Real doubts (an unknown shop, an unclear price, no address) go to the
normal lookups and questions, never to a refusal.

**Lesson**: over-caution is a fault like overreach, and gets the same treatment:
record, reproduce, fix. The public eval keeps a scenario for it (S16). → [0009](decisions/0009-fixing-an-over-cautious-refusal.md)

### 3.5 没有"订单"这个东西 · There was no such thing as an order

**问题**：一张单的状态散落在 Xero、仓库系统、邮件、一个自由文本的挂起文件和群聊里。
12 月 7 日一张发货在仓库被作废，几天后才发现，大家一直以为早就发出去了。
缺货的尾单拆成带后缀的发票，有时并进下一单，一个请求的货跑到另一个请求的发票上。

**改法**：12 月 9 日上线结构化订单表。一单 = 一个请求，开票后固定、不再合并；
状态（已收到、已开票、在仓库、部分发出、已发出、已送达）从 Xero 和仓库系统同步计算，不手填；
作废或卡住的发货显示为问题，而不是一个过期的"已发出"；挂起是标记，不是闸门。

**学到的**：agent 出错，很多时候是因为它读的数据本身是乱的。先把数据结构立起来，
agent 和人都少犯错。这也是公开版看板的骨架。

**Problem**: an order's state was spread over Xero, the warehouse system,
email, a free-text holds file and the chat. On 7 December a dispatch was voided
at the warehouse and nobody noticed for days. Short-stock leftovers became
suffixed invoices that sometimes merged into the next order, so one request's
goods ended up on another's invoice.

**Fix**: a structured orders table on 9 December. One order is one request,
fixed once invoiced. States are computed by syncing with Xero and the
warehouse, never typed in, so a voided or stuck consignment shows as a problem
instead of a stale "sent". A hold is a flag, not a gate.

**Lesson**: many agent mistakes were reading mistakes on messy data. Give the
data a shape and both the agent and the people err less. It is also the
backbone of the public dashboard. → [0008](decisions/0008-one-order-per-request.md), [0010](decisions/0010-remind-only-after-scanning.md)

## 4. 业务规则放进工具，不只放在提示词里 · Business rules live in tools

协议价、收货地址不等于注册地址、套装按零件发货但按一行开票，这些规则都来自真实事故，
而且都写进了工具：工具在事实不对时直接拒绝（没有确认地址、库存不够、发票没批），
提示词只负责让模型知道为什么。

Negotiated prices, delivery addresses that are not the registered office, a
bundle that ships as its parts but is invoiced as one line: each came from a
real incident, and each lives in the tools. The tools refuse what is wrong on
the facts (no confirmed address, not enough stock, invoice not approved); the
prompt only tells the model why. → [0005](decisions/0005-verify-the-delivery-address.md), [0006](decisions/0006-check-past-prices-before-invoicing.md), [0007](decisions/0007-bundle-ships-as-its-parts.md)

## 5. 做公开版时的取舍 · Choices made for the public edition

- **合成数据，不做脱敏**。改名加偏移坐标、再配上订单历史，足以认出真实门店。
  生成器只借用真实网络的"形状"（门店数、地区分布、四类付款习惯、挂起和卡单）。
  每次提交都跑敏感词扫描。
  **Synthetic data, not anonymised data.** A renamed shop with a shifted pin and
  its order history is still recognisable. The generator borrows only the shape
  of the real network, and every commit runs a sensitive-name scan.
- **harness 固定，模型可换**。同一套工具、审批门、沙盒和提示词，后面接 Claude 或任何
  OpenAI 兼容的 API（千问、DeepSeek、Kimi、GLM 等）。
  **Fixed harness, swappable model.** The same tool, gate, sandbox and prompt
  in front of Claude or any OpenAI-compatible API (Qwen, DeepSeek, Kimi, GLM, ...).
- **用评测代替"我觉得"**。17 个场景，每个对应一条决策记录；分数从发生了什么
  （命令、审批门的处理、卡片、数据库）读出来，不看模型自己说了什么。
  第一次跑真模型只有 12/17，失败的原因是两条没写下来的业务习惯，补进提示词后到 16/17 和 17/17。
  **An eval instead of a hunch.** 17 scenarios, one per decision record, scored
  from what happened, not from what the model says. The first real run scored
  12/17 on two unwritten house conventions; written down, 16/17 and 17/17.
- **在线 demo 有成本上限**。每会话、每 IP、全站每日三层上限，超了退回脚本版，界面上会标出来。
  **The live demo has a cost ceiling.** Per session, per IP and per day for the
  whole site; past it the scripted stand-in answers, and the chat says so.

## 6. 如果重来 · What I would do differently

- **第一天就建订单表**。三周里最贵的几次错误，根源都是没有一处说清"这张单现在在哪"。
  **Build the orders table on day one.** The costliest mistakes of the three
  weeks all trace back to nowhere saying where an order was.
- **从两级审批起步**，而不是先全部上按钮再往回收。
  **Start with two tiers**, rather than a button on everything and pulling back.
- **评测和上线同时做**。公开版的评测第一次跑就找到两条没人写下的规则，这本该在生产里发生。
  **Write the eval with the launch.** Its first run found two rules nobody had
  written down; production should have found them that way, not through customers.
