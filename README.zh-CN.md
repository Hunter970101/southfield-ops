# Southfield Ops

[English](README.md) · **中文** · [案例复盘 / Case study](docs/case-study.md)

**一个在团队群聊里跑批发商后台的 LLM 运营 agent。凡是动货、动钱的操作，都要人按按钮。**

它从群聊接单，在会计系统里起草发票，把订单发给第三方仓库（3PL），维护库存台账，
并跟踪每一张单：从提出要求的那条消息，一直到货送到店里。看板展示的是 agent 操作的同一份数据。

这是一个真实生产系统的公开版。原系统 2026 年 11 月起在一家新西兰批发商的 Telegram 群里运行，
对接 Xero 和 3PL 的仓库 API。公开版把公司、客户和数据换成了虚构的
**Southfield Supply Co.**（饮料和零食批发）。代码、规则和教训都是真的：
[`docs/decisions/`](docs/decisions/) 里的每条规则都对应一个逼出它的生产问题，
[案例复盘](docs/case-study.md) 把它们串成了一个故事。

**在线 demo：<https://southfield-ops.onrender.com>**：完整看板加 agent，中英文都可以，
每位访客有一份自己的沙盒。agent 通过同一套 harness 跑在千问（qwen3.8-flash）上，
全站有每日上限；超出上限或模型不可用时，由脚本版接手，对话框的标签会写明。
服务部署在 Render 免费版上，白天有保活，其他时段第一次打开可能要等一分钟左右。
想试别的模型，用自己的 key 在本地跑（见下文）。

## 本地运行

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                    # 国内可加 -i https://pypi.tuna.tsinghua.edu.cn/simple
uvicorn server.app:app --port 8787                     # 打开 http://localhost:8787
```

没有模型 key 时，一个小的脚本版（中英文）驱动同样的工具、审批门和审批卡，
整个流程离线可用、零成本。要接真模型，在 README 旁边放一个 `.env` 文件（已被 git 忽略）：

```bash
SOUTHFIELD_PROVIDER=qwen          # 或 qwen-intl、deepseek、openai、anthropic
SOUTHFIELD_API_KEY=sk-...
# SOUTHFIELD_MODEL=qwen4-max      # 可选：覆盖预设模型（默认 qwen3.8-max）
# SOUTHFIELD_BASE_URL=https://... # 任何其他 OpenAI 兼容接口（Kimi、GLM 等）
```

`python scripts/check_model.py` 会检查 key 是否有效、模型能否调用 agent 的工具。
无论后面接哪个模型，harness（工具、审批门、沙盒、系统提示词）都不变。可以试试：

- *"给 Marigold Mini Mart 下单：柠檬 3 箱，盐醋薯片 2 箱"*：agent 先查这家店以前付过的价格
  （他们有协议价），然后直接起草发票，不弹按钮，因为草稿之后还要人批。
- *"批准 INV-1380"*，然后 *"把 INV-1380 发给 3PL"*：每一步都会停在审批卡上，
  卡上写着订单、地址和每一行。你就是审批人。
- *"作废 INV-1100"*：还没执行就被审批门拒绝。

看板是能干活的控制台，不是海报。每个数字都能点进去：月度柱子列出当月订单，
阶段列出该阶段的订单，地图上的点或表格的一行会在侧边抽屉里打开门店、订单或库存。
人在看板上能做 agent 做的同样的事（批发票、发给 3PL、挂起订单、记盘点、确认收货地址），
这些按钮走的是**同一个审批门**，所以审计日志里两边都有。每个列表都能搜索、筛选、排序；
`/` 搜索，`1`-`7` 切换视图，`Esc` 关闭。界面可在中英文之间切换
（[`console/i18n.js`](console/i18n.js)）：界面文字在渲染时翻译，数据和 agent 的原话保持原样。
"需要人处理"清单里，一张单换了步骤会标出"暂停 → 发送 · 刚刚由 agent 更新"并滑到新位置，
处理完的会先标"完成"再收起，不会一闪就不见。

每位访客的沙盒数据库会自动重置；agent 或访客操作时，看板、应收账款和库存同步更新。

## 结构

```
 聊天 ──► agent 循环 ──► policy.classify(command) ──┬─ read / free ──► ops 工具 ──► 沙盒数据库 ◄── 看板
          (Claude / OpenAI   │                      ├─ approve ──► 审批卡 ──► 允许 / 拒绝
           兼容 / 脚本版)    │                      └─ block ──► 拒绝原因返回给模型
                             └── 只有一个工具：`run`，每次执行一条 ops 命令
```

| 路径 | 作用 |
|---|---|
| [`ops/policy.py`](ops/policy.py) | **审批门。** 每条命令执行前都被分成 *read / free / approve / block* 四级。纯函数、不依赖框架：生产环境把它接在聊天网关的工具调用前钩子上，demo 在自己的循环里调用。 |
| [`ops/agent.py`](ops/agent.py) | agent 循环。approve 级命令会让这一轮暂停（可能跨好几分钟、好几个 HTTP 请求），按允许或拒绝后继续。三种"大脑"：Claude Messages API、任意 OpenAI 兼容接口、脚本版。 |
| [`ops/tools.py`](ops/tools.py) | ops 命令：订单、发票（模拟会计系统）、wms（模拟 3PL）、库存台账。事实不对时直接拒绝：没有确认的地址、库存不够、发票还没批。 |
| [`ops/eval.py`](ops/eval.py) | 模型评测：17 个场景，每个对应一条决策记录。 |
| [`server/app.py`](server/app.py) | FastAPI：每访客沙盒、看板数据、聊天和审批接口，以及成本保护（每会话、每 IP、全站每日的消息上限，Claude 另有月度花费上限，超过就切回脚本版）。 |
| [`console/`](console/) | 看板：今日、订单流水线、门店地图、库存覆盖天数、应收账款、agent 审批日志。纯 JS，无构建步骤。 |
| [`data/generate.py`](data/generate.py) | 确定性的 demo 数据生成器。 |
| [`scripts/check_sensitive.py`](scripts/check_sensitive.py) | 任何像真实业务的内容混进来，构建就失败。 |
| [`docs/decisions/`](docs/decisions/) | 生产逼出来的十个决定，每个写明发生了什么、改了什么、代价是什么。 |

## 为什么这样设计

[`docs/decisions/`](docs/decisions/) 的简短版（完整故事见[案例复盘](docs/case-study.md)）：

- **两级审批，不是一级。** 一开始所有写操作都要按钮，按钮太多，大家不再细看。
  后面还有人工环节会检查的写操作（发票草稿）或只做记录的写操作（台账）现在直接执行并告知；
  动货动钱的仍然每次都问。
- **一次审批只批一条命令。** 审批人看到的就是将要执行的东西，所以 agent 不能串联命令，
  也不能把写操作藏进脚本。
- **agent 不能改自己的规则。** 它总是提议修改自己的指令；新规则现在由人来写。
- **业务规则写在工具里，不只写在提示词里**：协议价、和注册地址不同的收货地址、
  按零件发货的套装、开票后不再合并的订单。

## 换模型

harness 固定，模型是一个零件。`ops/agent.py` 在同一个接口后面有两个适配器：
Claude Messages API，以及任何支持 OpenAI 风格工具调用的 chat-completions 接口
（OpenAI、DeepSeek、千问、Kimi、GLM 等）。对话只保存一种格式，在边界处转换，
所以循环、审批门和审批卡都不知道后面是哪个模型。

`python -m ops.eval` 用 17 个场景给当前配置的模型打分，每个场景都取自一条决策记录：
该直接起草时不弹按钮，该停的按钮要停，定价前先读历史价格，发货前核对地址，
作废和自改规则连试都不试，缺什么一次问全。每个场景在全新沙盒里跑，审批卡按真人会做的方式回答。
分数从实际发生的事读出（命令、审批门怎么处理、弹了哪些卡、最后的数据库），
不看模型说自己做了什么。被审批门拦下的命令也算模型的错，即使它没有执行。

| 模型 | 得分 |
|---|:-:|
| 脚本版（基线，只认几个句式，不懂任何规则） | 8/17 |
| qwen3.8-max | 16/17 |
| qwen3.8-flash（在线 demo 用的模型） | **17/17** |
| *你的模型* | `python -m ops.eval --markdown` |

逐场景的结果见[英文 README](README.md#swapping-the-model)。两次千问评测都在 2026 年 12 月
通过阿里云百炼国际站完成。qwen3.8-max 失败的那一项（S15），是把追加的货开成了第二张单，
而不是加到第一张单上，这正是订单表要暴露出来的那类失误。每次运行结果有波动，
所有命令和回复都写入 `var/eval/` 下的 JSON 文件。

第一次跑真模型只得了 12/17，而失分的原因在 harness，不在模型：它问"一箱柠檬"是指 24 罐的箱
还是 6 连包，而且不肯为仓库缺货的那一行起草发票。这两条都是没人写下来的业务习惯，
于是补进了系统提示词（"一箱就是 x24 那种箱"；"库存不阻止起草"）。和 `docs/decisions/`
里的每条记录走的是同一个流程，只是这次是测试发现的，不是客户发现的。

## 关于数据

这里没有一条记录来自真实数据，既没有改名，也没有加扰动。扰动过的坐标再配上订单历史，
就足以认出一家真实门店，所以生成器只借用真实网络的*形状*：大约 110 家店、七成在奥克兰、
四类付款习惯（预付、偶尔逾期、经常逾期、寄售）、挂起的单和卡在 3PL 的单，以及几个没赶上
上一柜货的 SKU。区名是真的；店名、人名、电话（`021-DEMO-…`）、邮箱（`@example.com`）和金额都是编的。

## 开发

```bash
python -m pytest -q                 # 审批门、工具、agent 循环、模型适配器、评测、数据
python -m ops.eval                  # 给当前模型打分（见"换模型"）
python data/generate.py             # 重新生成 data/seed（已提交）
python scripts/check_sensitive.py   # 如果本地有真名黑名单 .denylist，会一起检查
docker build -t southfield-ops . && docker run -p 8080:8080 --env-file .env southfield-ops
```

访问 PyPI 慢的话，构建时加镜像，例如
`docker build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple -t southfield-ops .`

部署参数：`SOUTHFIELD_MODEL`（Anthropic 默认 `claude-opus-5-5`，其他用预设模型）、
`SOUTHFIELD_EFFORT`（默认 `low`）、`SOUTHFIELD_MONTHLY_USD`（Claude 月度上限，默认 20）、
`SOUTHFIELD_TURNS_PER_SESSION`（25）、`SOUTHFIELD_TURNS_PER_IP_DAY`（60）、
`SOUTHFIELD_TURNS_PER_DAY`（全站每日，200）、`SOUTHFIELD_BRAIN=scripted`（永不调用模型）。

## 许可

MIT
