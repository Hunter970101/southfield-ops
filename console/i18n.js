/* Chinese / English switch for the console.
   app.js writes English. This layer watches the page and swaps each piece of UI text for its Chinese form when the
   language is zh, keeping the English so switching back restores it. Data (shop names, SKUs, commands, the agent's
   own words) is never in the dictionary, so it is left alone. */
(function () {
  'use strict';

  // Exact UI strings.
  const D = {
    // nav, frame
    'Today': '今日', 'Pipeline': '订单流程', 'Orders': '订单', 'Stores': '店铺', 'Stock': '库存', 'Money owed': '应收款',
    'Approval log': '审批记录', 'Reset demo': '重置演示', 'Code': '代码', 'Ops agent': '运营 agent',
    'Drinks & snacks wholesale · demo': '饮料零食批发 · 演示', 'Code on GitHub': 'GitHub 上的代码',
    'Throw this sandbox away and start a fresh one': '丢掉这个沙盒，重新开一个',
    'Fictional business, real NZ suburbs. Your sandbox is private and resets after a few hours.': '虚构的公司，真实的新西兰城区。你的沙盒只有你能看到，几小时后自动重置。',
    'Scripted demo': '脚本演示', 'Which brain answers the chat': '由谁来回答对话',
    'Answers come from the Claude API.': '回答来自 Claude API。',
    'No model key configured, or the demo budget is used up: a scripted stand-in drives the same tools and approval gate.': '没有配置模型密钥，或演示预算已用完：由脚本代替，调用同样的工具，走同样的审批门。',
    'This is the team chat the agent works in. Ask it something, or give it an order. Anything that moves goods or money stops for': '这是 agent 工作的团队群聊。可以问它问题，也可以直接下单。凡是动货动钱的操作，都要等',
    'you': '你', 'to press Allow - that is the point.': '点 Allow 才会执行——这正是重点。',
    'Ask, or give it an order (Enter to send)': '提问或下单（回车发送）', 'Message the agent... (Enter to send)': '给 agent 发消息……（回车发送）',
    'Answer the approval card first': '请先处理审批卡片', 'Message the agent': '给 agent 发消息', 'Send': '发送',
    'Chat with the operations agent': '与运营 agent 对话', 'Sections': '栏目',
    "Give me today's order report": '给我今天的订单报告', 'Who owes us money?': '谁欠我们钱？',
    'Order for Marigold Mini Mart: 3 cases of lemon, 2 cartons of salt and vinegar chips': '给 Marigold Mini Mart 下单：柠檬汽水 3 箱，盐醋薯片 2 箱',
    "What's running low?": '哪些货快没了？', 'Void INV-1100': '作废 INV-1100',
    'Needs your approval - this moves goods or money. You are the approver.': '需要你审批——这一步动货或动钱，你是审批人。',
    'Runs exactly:': '实际执行：', 'Allow once': '允许这一次', 'Deny': '拒绝', 'Cancel': '取消',
    'Could not reach the server.': '连不上服务器。', 'Answer the approval card in the chat first.': '请先在对话里处理审批卡片。',
    // page heads
    'Nothing needs a person right now': '现在没有需要人处理的事', 'Search orders, shops, SKUs': '搜索订单、店铺、SKU',
    'Every open order, by stage': '所有未完成订单，按阶段', 'Every order since June': '6 月以来的全部订单', 'The shop network': '店铺网络',
    'Cover by warehouse': '各仓库存可售天数', 'Who owes what, and how late': '谁欠多少、逾期多久', 'What ran, and who said yes': '执行了什么、谁批准的',
    // KPIs
    'Open orders': '未完成订单', 'Invoiced, 30 days': '近 30 天开票', 'incl GST': '含 GST', 'Owed to us': '应收', 'Lines running low': '快缺货的品',
    'under 14 days of cover': '可售不足 14 天', 'Agent, 30 days': 'Agent 近 30 天', 'Ran without asking': '无需询问直接执行',
    'reads and low-risk writes': '只读和低风险写入', 'Approved by a person': '人工批准', 'Denied': '被拒绝', 'stopped and asked instead': '停下来改为询问',
    'Blocked by the gate': '被审批门拦截', 'never ran': '从未执行',
    // queue
    'Needs a person': '需要人处理', 'Anything that moves goods or money waits here for a yes. The buttons go through the same gate as the agent.': '凡是动货动钱的事都在这里等人点头。这些按钮和 agent 走同一个审批门。',
    'Approve': '批准', 'Stuck': '卡住', 'On hold': '暂停', 'Overdue': '逾期', 'Restock': '补货', 'Ask agent': '问 agent', 'Review': '查看', 'Open': '打开',
    'All clear.': '全部处理完了。', 'Show fewer': '收起',
    // cards, charts
    'Invoiced by month': '每月开票额', 'Incl GST. Click a month to list its orders.': '含 GST。点某个月查看当月订单。',
    'From the accounting system and the 3PL, never typed in. Click a stage.': '数据来自会计系统和 3PL，不是手填的。点某个阶段筛选。',
    'Holds are flags on top of a stage, so the work goes on around them.': '暂停只是挂在阶段上的标记，其他工作照常推进。',
    'Restock first': '优先补货', "Days of cover = on hand / last 30 days' sales; the worse warehouse counts.": '可售天数 = 现有库存 ÷ 近 30 天销量；按情况更差的仓库算。',
    'What happened last': '最近发生了什么', 'Every command the agent or a person ran, and who said yes.': 'agent 或人执行的每条命令，以及谁批准的。',
    'Invoiced value by month': '每月开票额', 'Click to list them': '点击查看', '(to date)': '（截至今天）', 'Nothing low.': '没有缺货的。',
    // tables
    'SKU': 'SKU', 'Product': '产品', 'Cover': '可售', 'When': '时间', 'Command': '命令', 'Outcome': '结果', 'By': '执行人', 'via agent': '经 agent',
    'Date': '日期', 'Invoice': '发票', 'Shop': '店铺', 'Suburb': '城区', 'Stage': '阶段', 'Flags': '标记', 'Total': '合计', 'Owed': '欠款', 'Due': '到期',
    'Store': '店铺', 'Grade': '等级', 'Pays': '付款习惯', 'Rep': '业务员', 'Lifetime': '累计', 'Last order': '最近下单', 'Sold 30d': '30 天销量',
    'Status': '状态', 'cover': '可售', 'Invoices': '发票数', 'Oldest due': '最早到期', 'Qty': '数量', 'Unit': '单价', 'Amount': '金额',
    'Warehouse': '仓库', 'Type': '类型', 'Ref': '单号', 'Total incl GST': '含 GST 合计', 'Nothing matches.': '没有匹配的。',
    'No orders match. Clear a filter.': '没有匹配的订单，清掉一个筛选试试。', 'No stores match.': '没有匹配的店铺。', 'No lines match.': '没有匹配的品。',
    'Nobody matches.': '没有匹配的。', 'Showing the first 250. Narrow it with a filter.': '只显示前 250 条，用筛选缩小范围。',
    // states, holds, payers, regions, stages
    'Received': '已收到', 'Invoiced': '已开票', 'At 3PL': '在 3PL', 'Part shipped': '部分发出', 'Shipped': '已发出', 'Delivered': '已送达', 'Cancelled': '已取消',
    'No confirmed address': '地址未确认', 'Someone said wait': '有人说先等等', 'Waiting for stock': '等库存', 'Pickup arranged': '已约自提',
    'Prepays': '预付', 'Sometimes late': '偶尔拖欠', 'Usually late': '经常拖欠', 'Consignment': '寄售', 'Customer': '客户',
    'Auckland': '奥克兰', 'Christchurch': '基督城', 'Rest of North Island': '北岛其他地区', 'South Island': '南岛', 'North Island': '北岛',
    'lead': '线索', 'contacted': '已联系', 'sampled': '已送样', 'active': '合作中', 'lapsed': '流失', 'hold': '暂停',
    'Out': '断货', 'Under a week': '不足一周', 'Under two weeks': '不足两周', 'OK': '充足', 'Stuck at 3PL': '卡在 3PL', 'draft invoice': '草稿发票',
    // tiers
    'read': '只读', 'ran, no button': '直接执行', 'ran': '已执行', 'approved': '已批准', 'denied': '已拒绝', 'blocked': '已拦截', 'timed out': '超时',
    'failed': '失败', 'stock': '库存', 'free': '直接执行',
    // filters
    'All': '全部', 'Draft invoice': '草稿发票', 'Ready to send': '可以发货', 'Everywhere': '所有地区', 'North': '北岛', 'South': '南岛',
    'Search shop, invoice, suburb': '搜索店铺、发票、城区', 'Nothing here': '暂无',
    'A stage comes from the accounting system and the 3PL, never typed in. Click a card for the whole order; its button does the next step, through the same approval gate as the agent.': '阶段来自会计系统和 3PL，不是手填的。点卡片看整张订单；卡片上的按钮执行下一步，和 agent 走同一个审批门。',
    'Search invoice, order, shop, suburb': '搜索发票、订单、店铺、城区', 'Any payment': '任意付款状态', 'Draft': '草稿', 'Unpaid': '未付', 'Paid': '已付',
    'Search shop, suburb, city': '搜索店铺、城区、城市', 'Customers': '客户', 'Prospects': '潜在客户', 'Lapsed': '流失', 'Rest of North': '北岛其他',
    'Any rep': '任意业务员', 'No rep': '无业务员', 'Customer (size = lifetime spend)': '客户（大小 = 累计消费）', 'Prospect': '潜在客户',
    'Real suburbs, invented shops. Hover or click a pin.': '城区是真实的，店铺是虚构的。悬停或点击图钉。',
    'Search SKU, product, flavour': '搜索 SKU、产品、口味', 'All lines': '全部品类', 'Sparkling': '气泡饮料', 'Snacks': '零食', 'Equipment': '设备',
    'Any cover': '任意可售天数', 'Needs restock': '需要补货',
    "On hand is always the sum of the stock ledger's movements; a number is never typed over. Click a line for its history, its buyers and to record a count.": '现有库存永远等于库存流水的合计，从不直接改数字。点某一行看历史、买家，或录入盘点。',
    'Owed, by how late': '欠款按逾期时长', 'Approved invoices not fully paid, by days past due (20th of the next month). Click to filter.': '已批准但没付清的发票，按逾期天数分组（到期日为次月 20 号）。点击筛选。',
    'Not due yet': '未到期', '1-30 days late': '逾期 1–30 天', '31-60 days late': '逾期 31–60 天', 'Over 60 days': '逾期超过 60 天',
    'Four kinds of payer': '四类付款客户', 'Chasing differs by kind: consignment is settled monthly for what sold, not chased. Click to filter.': '催款方式因类而异：寄售按月结算已售部分，不催款。点击筛选。',
    'Search shop or suburb': '搜索店铺或城区', 'The approval gate': '审批门',
    'Every command is classified before it runs (ops/policy.py): read, free, approve or block. A draft invoice runs at once because a person still approves the invoice; anything that moves goods or money waits for Allow, every time. The buttons on this dashboard go through the same gate.': '每条命令执行前都会先分级（ops/policy.py）：只读、直接执行、需审批、拦截。草稿发票直接执行，因为发票本身还要人批；凡是动货动钱的，每次都要等人点 Allow。看板上的按钮也走同一个审批门。',
    'Search command, person, order': '搜索命令、人、订单', 'Read': '只读', 'Ran, no button': '直接执行', 'Approved': '已批准', 'Blocked': '已拦截',
    'Anyone': '任何人', 'Agent': 'Agent', 'Dashboard': '看板',
    // next steps, drawer actions
    'Approve invoice': '批准发票', 'Release hold': '解除暂停', 'Send to 3PL': '发给 3PL', 'Mark shipped': '标记已发出', 'Mark delivered': '标记已送达',
    'Put on hold': '暂停', 'Add note': '加备注', 'Ask the agent': '问 agent', 'Hold': '暂停', 'Save note': '保存备注', 'Why, in a few words': '简单说下原因',
    'Note for the team': '给团队的备注', 'Lines': '明细', 'History': '历史', '3PL': '3PL', 'Cancel this order': '取消这张订单', 'Reason': '原因',
    'Cancel order': '取消订单', 'Cancelling needs an approval, like anything that changes money.': '取消订单需要审批，和所有动钱的操作一样。',
    'No commands recorded.': '没有命令记录。', 'ships as its parts': '拆成零件发货', 'Cancelled.': '已取消。',
    'Stuck at the 3PL.': '卡在 3PL。', 'Sent more than two days ago and not picked yet. The agent raises it in the morning report.': '发出超过两天还没拣货，agent 会在早报里提出来。',
    'The registered office is not where the shop takes deliveries.': '注册地址不是店铺的收货地址。', 'Confirm the delivery address': '确认收货地址',
    ', then release the hold.': '，然后解除暂停。', 'Not found': '找不到', 'Loading...': '加载中……', 'Close': '关闭',
    'Orders ': '订单', 'Start an order with the agent': '让 agent 下单', 'Ask what they owe': '问欠多少', 'Suburb on Google Maps': '在 Google 地图上看城区',
    'Delivery address not confirmed.': '收货地址未确认。', 'Spend by month': '每月消费', 'Details': '详情', 'Owner': '店主', 'Phone': '电话', 'Email': '邮箱',
    'Delivery address': '收货地址', 'None': '无', 'Ungraded': '未分级', 'Confirm and save': '确认并保存', 'Save changes': '保存修改', 'Saving...': '保存中……',
    'Agreed prices': '协议价', 'The agent checks these before drafting, so an invoice never goes out at list price by mistake.': 'agent 起草前会先查这些，避免误按标价开票。',
    'No orders yet.': '还没有订单。', 'Nothing changed.': '没有改动。', 'Record a count': '录入盘点',
    'A stocktake difference goes in as a movement with a reason. It needs an approval, because it changes what the business owns.': '盘点差异作为一条带原因的库存流水录入。需要审批，因为它改变了公司的资产。',
    '+/- qty': '+/- 数量', 'Adjust': '调整', 'Top buyers': '主要买家', 'Ledger': '流水', 'No movements.': '没有流水。', 'no recent sales': '最近没有销售',
    'On hand, last 120 days': '近 120 天库存', 'Not done.': '没有执行。',
    'This needs a yes': '这一步需要你点头', 'Approval needed': '需要审批',
    'It moves goods or money, so the gate asks every time - the same card the team gets in chat.': '它动货或动钱，所以审批门每次都会问——和团队在群里收到的卡片一样。',
    'Ask, or place an order': '提问或下单', 'Open the ops agent': '打开运营 agent', 'Close the agent': '收起 agent',
    'New': '新', 'Resolved': '已解决', '✓ Done': '✓ 完成',
    'by the agent, just now': '刚刚由 agent 更新', 'by you, just now': '刚刚由你更新', 'updated, just now': '刚刚更新',
    'sent to the 3PL': '已发给 3PL', 'part shipped': '部分发出', 'shipped': '已发出', 'delivered': '已送达', 'cancelled': '已取消',
    'no longer needs a person': '不再需要人处理',
    'AKL': '奥克兰', 'CHC': '基督城', 'you (dashboard)': '你（看板）',
    'Purchase': '采购入库', 'Sale': '销售', 'Stocktake': '盘点', 'Transfer In': '调入', 'Transfer Out': '调出',
    'sparkling': '气泡饮料', 'snacks': '零食', 'equipment': '设备', 'bundle': '套装',
  };
  // Words inside longer sentences (warehouse, method, payer) get the same treatment.
  const w = s => D[s] || ({ courier: '快递', van: '货车', pickup: '自提', freight: '货运' }[s]) || s;

  const R = [
    [/^(\d+) things? needs? a person today$/, (m, n) => `今天有 ${n} 件事需要人处理`],
    [/^(\d+) on hold · (\d+) stuck$/, (m, a, b) => `${a} 单暂停 · ${b} 单卡住`],
    [/^(\$[\d,.]+) overdue$/, (m, a) => `逾期 ${a}`],
    [/^(\d+) asked a person · (\d+) blocked$/, (m, a, b) => `${a} 次问人 · ${b} 次被拦`],
    [/^Show all (\d+) →$/, (m, n) => `显示全部 ${n} 条 →`],
    [/^Answers come from the model configured on the server: (.+)$/, (m, a) => `回答来自服务器上配置的模型：${a}`],
    [/^Where the (\d+) open orders are$/, (m, n) => `${n} 张未完成订单在哪个阶段`],
    [/^Draft from (.+?)(?:'s)? request · (\d+) lines? · (.+)$/, (m, who, n, sub) => `${who === 'a' ? '' : who + ' 提的'}请求生成的草稿 · ${n} 行 · ${sub}`],
    [/^Approved · ships from (\S+) by (\S+) · (.+)$/, (m, wh, how, sub) => `已批准 · 从${w(wh)}${w(how)}发货 · ${sub}`],
    [/^At the 3PL more than two days, not picked(.*)$/, (m, rest) => `在 3PL 超过两天还没拣货${rest}`],
    [/^(.+) · oldest due (.+), (\d+) days late$/, (m, p, d, n) => `${w(p)} · 最早 ${d} 到期，已逾期 ${n} 天`],
    [/^(.+) · (\d+) invoices?$/, (m, name, n) => `${name} · ${n} 张发票`],
    [/^Auckland (-?\d+) · Christchurch (-?\d+) · (\d+) sold in 30 days$/, (m, a, c, s) => `奥克兰 ${a} · 基督城 ${c} · 30 天卖出 ${s}`],
    [/^(\d+) of (\d+) (.+)$/, (m, a, b, noun) => NOUN[noun] ? `${a} / ${b} ${NOUN[noun]}` : null],
    [/^(\d+) (open orders|orders|stores|lines|shops owing|commands|invoices)$/, (m, a, noun) => `${a} ${NOUN[noun]}`],
    [/^(\$[\d,.]+) invoiced · (\$[\d,.]+) still owed, in this list$/, (m, a, b) => `本列表开票 ${a} · 仍欠 ${b}`],
    [/^(\d+) days late$/, (m, n) => `逾期 ${n} 天`],
    [/^median wait (\d+) min$/, (m, n) => `等待中位数 ${n} 分钟`],
    [/^(\d+) left$/, (m, n) => `剩 ${n} 条`],
    [/^(\d+) low$/, (m, n) => `${n} 个缺货`],
    [/^Invoiced (\$[\d,.]+)$/, (m, a) => `开票 ${a}`],
    [/^Paid so far (\$[\d,.]+)$/, (m, a) => `已收 ${a}`],
    [/^(\S+) · asked (.+) by (.+) · (\S*) from (.+)$/, (m, id, d, who, how, wh) => `${id} · ${d} 由 ${who} 提出 · 从${w(wh)}${w(how)}`],
    [/^On hold: (.+)\.$/, (m, h) => `暂停：${w(h)}。`],
    [/^Deliver to (.+)$/, (m, a) => `送货地址：${a}`],
    [/^Registered office: (.+)$/, (m, a) => `注册地址：${a}`],
    [/^Paid (.+)$/, (m, d) => `已付 ${d}`],
    [/^Owed, due (.+)$/, (m, d) => `欠款，${d} 到期`],
    [/^Shipped (.+)$/, (m, d) => `${d} 已发出`],
    [/^Delivered (.+)$/, (m, d) => `${d} 已送达`],
    [/^Consignment$/, () => '寄售'],
    [/^by (.+?)( · waited (\d+) min for a yes)?$/, (m, who, x, n) => `执行人 ${who}${n ? ` · 等了 ${n} 分钟才批` : ''}`],
    [/^agent, asked by (.+?)( · waited (\d+) min for a yes)?$/, (m, who, x, n) => `agent，由 ${who} 发起${n ? ` · 等了 ${n} 分钟才批` : ''}`],
    [/^(\d+) sold in 30d · (\d+) days cover$/, (m, s, c) => `30 天卖出 ${s} · 可售 ${c} 天`],
    [/^(\d+) sold in 30d · no recent sales$/, (m, s) => `30 天卖出 ${s} · 最近没有销售`],
    [/^last (.+)$/, (m, d) => `最近 ${d}`],
    [/^Pays: (.+)$/, (m, p) => `付款习惯：${p === 'not a customer yet' ? '还不是客户' : w(p)}`],
    [/^(.+) · (lead|contacted|sampled|active|lapsed)$/, (m, sub, st) => `${sub} · ${D[st]}`],
    [/^Last order (.+)$/, (m, d) => `最近下单 ${d}`],
    [/^Saved (.+): (.+)\.$/, (m, name, f) => `已保存 ${name}：${f}。`],
    [/^(sparkling|snacks|equipment|bundle) · list (\$[\d,.]+)(.*)$/, (m, line, p, rest) => `${D[line]} · 标价 ${p}${rest}`],
    [/^(\S+) · (.+) · (Auckland|Rest of North Island|South Island)$/, (m, id, place, reg) => `${id} · ${place} · ${D[reg]}`],
    [/^(.+) →$/, (m, s) => D[s] ? `${D[s]} →` : null],
    [/^(.+): (\d+)$/, (m, s, n) => D[s] ? `${D[s]}：${n}` : null],
  ];
  const NOUN = { 'open orders': '张未完成订单', orders: '张订单', stores: '家店铺', lines: '个品', 'shops owing': '家欠款店铺', commands: '条命令', invoices: '张发票' };

  function tr(text) {
    const [, lead, body, trail] = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!body) return text;
    const t = body.replace(/\s+/g, ' ');            // markup line breaks inside a sentence do not matter
    let out = D[t];
    if (out == null) for (const [re, fn] of R) { const m = t.match(re); if (m) { out = fn(...m); if (out != null) break; } }
    return out == null ? text : lead + out + trail;
  }
  // A tooltip is HTML in an attribute: translate the text between tags.
  const trHtml = s => s.replace(/(^|>)([^<]+)(?=<|$)/g, (m, a, txt) => a + tr(txt));

  const SKIP = '.msg.bot, .msg.user, .msg.err, .tool, pre, code, kbd, [data-i18n-skip], .maplibregl-ctrl-attrib';
  const ATTRS = ['placeholder', 'title', 'aria-label', 'data-tip'];
  const origText = new WeakMap(), origAttr = new WeakMap();
  let lang = 'en';

  function applyText(node) {
    if (node.parentElement && node.parentElement.closest(SKIP)) return;
    const orig = origText.has(node) ? origText.get(node) : node.data;
    const want = lang === 'zh' ? tr(orig) : orig;
    if (want !== node.data) { origText.set(node, orig); node.data = want; }
  }
  function applyAttrs(el) {
    if (el.closest(SKIP)) return;
    let o = origAttr.get(el);
    for (const a of ATTRS) {
      if (!el.hasAttribute(a)) continue;
      const cur = el.getAttribute(a);
      if (o && o[a] != null && cur !== o[a] && cur !== (o.t && o.t[a])) o[a] = null;   // app wrote a new value
      const orig = o && o[a] != null ? o[a] : cur;
      const want = lang === 'zh' ? (a === 'data-tip' ? trHtml(orig) : tr(orig)) : orig;
      if (want !== cur) {
        if (!o) { o = { t: {} }; origAttr.set(el, o); }
        o[a] = orig; o.t[a] = want; el.setAttribute(a, want);
      }
    }
  }
  function apply(root) {
    if (root.nodeType === 3) { applyText(root); return; }
    if (root.nodeType !== 1) return;
    applyAttrs(root);
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) n.nodeType === 3 ? applyText(n) : applyAttrs(n);
  }

  const rootEl = document.querySelector('.viz-root');
  new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'attributes') applyAttrs(m.target);
      else m.addedNodes.forEach(apply);
    }
  }).observe(rootEl, { childList: true, subtree: true, attributes: true, attributeFilter: ATTRS });

  const btn = document.getElementById('lang');
  function set(l, quiet) {
    lang = l === 'zh' ? 'zh' : 'en';
    try { localStorage.setItem('sf-lang', lang); } catch (e) { /* private mode */ }
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    btn.textContent = lang === 'zh' ? 'English' : '中文';
    btn.dataset.short = lang === 'zh' ? 'EN' : '中';
    btn.title = lang === 'zh' ? 'Switch to English' : '切换到中文';
    apply(rootEl);
    if (!quiet) window.dispatchEvent(new Event('sf-lang'));
  }
  btn.addEventListener('click', () => set(lang === 'zh' ? 'en' : 'zh'));

  let saved = null;
  try { saved = localStorage.getItem('sf-lang'); } catch (e) { /* private mode */ }
  set(saved || (/^zh/i.test(navigator.language) ? 'zh' : 'en'), true);
  window.SF_I18N = { set, get lang() { return lang; }, tr };
})();
