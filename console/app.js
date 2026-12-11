/* Southfield Ops console: dashboard views, detail drawers, actions through the approval gate, and the agent chat.
   No framework, no build step. Every write - from a button here or from the agent - goes through ops/policy.py. */
(function () {
  'use strict';

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = v => '$' + Number(v || 0).toLocaleString('en-NZ', { maximumFractionDigits: 0 });
  const money2 = v => '$' + Number(v || 0).toLocaleString('en-NZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const css = name => getComputedStyle($('.viz-root')).getPropertyValue(name).trim();
  const short = d => d ? new Date(d.slice(0, 10) + 'T00:00:00').toLocaleDateString(LOC(), { day: 'numeric', month: 'short' }) : '-';
  const q1 = s => '"' + String(s).replace(/"/g, "'") + '"';
  const jattr = o => esc(JSON.stringify(o));
  const LOC = () => document.documentElement.lang === 'zh-CN' ? 'zh-CN' : 'en-NZ';   // dates follow the language switch (i18n.js)

  const STATE_LABEL = { received: 'Received', invoiced: 'Invoiced', at_3pl: 'At 3PL', partially_shipped: 'Part shipped', shipped: 'Shipped', delivered: 'Delivered', cancelled: 'Cancelled' };
  const HOLD_LABEL = { address: 'No confirmed address', manual: 'Someone said wait', stock: 'Waiting for stock', pickup: 'Pickup arranged' };
  const PAY_LABEL = { prepaid: 'Prepays', occasional_late: 'Sometimes late', chronic_late: 'Usually late', consignment: 'Consignment' };
  const REGION_LABEL = { auckland: 'Auckland', other: 'Rest of North Island', south: 'South Island' };
  const STAGES = ['lead', 'contacted', 'sampled', 'active', 'lapsed'];
  const OPEN = ['received', 'invoiced', 'at_3pl', 'partially_shipped', 'shipped'];
  const VIEWS = ['overview', 'pipeline', 'orders', 'stores', 'stock', 'receivables', 'agent'];

  let data = null;
  let view = 'overview';
  let changed = new Set();
  let drawer = null;            // {kind, id}
  let regionBy = {};
  const F = {                   // filters per view
    overview: { q: '' },
    pipeline: { q: '', flag: 'all', region: 'all' },
    orders: { q: '', state: 'open', pay: 'all', region: 'all', month: '' },
    stores: { q: '', stage: 'all', rep: 'all', region: 'all' },
    stock: { q: '', line: 'all', status: 'all' },
    receivables: { q: '', bucket: 'all', pay: 'all' },
    agent: { q: '', tier: 'all', who: 'all' },
  };
  const S = {                   // sort per view: [key, direction]
    orders: ['created', -1], stores: ['overdue', -1], stock: ['cover_days', 1], receivables: ['overdue', -1],
  };

  /* ================================================================ data */
  async function api(url, body) {
    const r = await fetch(url, body === undefined ? { credentials: 'same-origin' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    return r.json();
  }

  async function load() {
    const prev = data;
    data = await api('/api/state');
    regionBy = Object.fromEntries(data.stores.map(s => [s.id, s.region]));
    if (prev) {
      const key = o => [o.state, o.invoice_status, o.hold, o.stuck, o.paid].join('|');
      const before = new Map(prev.orders.map(o => [o.id, key(o)]));
      changed = new Set(data.orders.filter(o => before.get(o.id) !== key(o)).map(o => o.id));
    }
    trackQueue();
    header();
    render();
    if (drawer) openDrawer(drawer.kind, drawer.id, true);
    if (data.session.pending && !$('.approval:not(.done)')) approvalCard(data.session.pending);
  }

  function header() {
    const b = data.session.brain;
    $('#brain').textContent = b === 'scripted' ? 'Scripted demo' : (data.session.brain_label || b);
    $('#brain').title = b !== 'scripted' ? 'Answers come from the model configured on the server: ' + (data.session.brain_label || b)
      : 'No model key configured, or the demo budget is used up: a scripted stand-in drives the same tools and approval gate.';
    $('#turns').textContent = data.session.turns_left + ' left';
    $('#n-today').textContent = queueItems().length || '';
    $('#n-pipeline').textContent = data.kpis.open_orders || '';
    $('#n-stock').textContent = data.kpis.low_stock ? data.kpis.low_stock + ' low' : '';
    $('#n-money').textContent = data.kpis.overdue > 0 ? '$' + (data.kpis.overdue / 1000).toFixed(1) + 'k' : '';
  }

  /* ================================================================ tooltip + toast */
  const tip = $('#tip');
  function showTip(e, html) {
    tip.innerHTML = html; tip.hidden = false;
    tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + 'px';
    tip.style.top = Math.min(e.clientY + 14, innerHeight - tip.offsetHeight - 8) + 'px';
  }
  document.addEventListener('mousemove', e => {
    if (e.target.closest && e.target.closest('svg.lines .hover')) return;
    const t = e.target.closest && e.target.closest('[data-tip]');
    if (t) showTip(e, t.dataset.tip); else tip.hidden = true;
  });

  function toast(text, kind = 'ok') {
    const t = document.createElement('div');
    t.className = 'toast ' + kind; t.innerHTML = text;
    $('#toasts').appendChild(t);
    setTimeout(() => t.classList.add('out'), 4500);
    setTimeout(() => t.remove(), 5000);
  }

  /* ================================================================ controls */
  function search(v, placeholder) {
    return `<label class="search"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M11 11l3.5 3.5" stroke="currentColor" stroke-width="1.6"/></svg>
      <input id="q" data-q="${v}" value="${esc(F[v].q)}" placeholder="${esc(placeholder)}" autocomplete="off"><kbd>/</kbd></label>`;
  }
  function seg(v, key, opts) {
    return `<div class="seg" role="group">${opts.map(([val, label, n]) =>
      `<button data-f="${v}.${key}" data-v="${esc(val)}" class="${F[v][key] === val ? 'on' : ''}">${esc(label)}${n != null ? ` <span class="n">${n}</span>` : ''}</button>`).join('')}</div>`;
  }
  function chipFilter(v, key, label, clear = '') {
    return label ? `<button class="fchip" data-f="${v}.${key}" data-v="${clear}">${esc(label)} <span aria-hidden="true">&times;</span></button>` : '';
  }
  function toolbar(...parts) { return `<div class="toolbar">${parts.filter(Boolean).join('')}</div>`; }
  function count(n, total, noun) { return `<span class="count">${n === total ? `${total} ${noun}` : `${n} of ${total} ${noun}`}</span>`; }

  function th(v, key, label, cls = '') {
    const [k, d] = S[v];
    const arrow = k === key ? (d > 0 ? '&#9650;' : '&#9660;') : '';
    return `<th class="sortable ${cls}${k === key ? ' sorted' : ''}" data-sort="${v}.${key}">${label}<span class="arrow">${arrow}</span></th>`;
  }
  function sorted(v, rows, get = {}) {
    const [k, d] = S[v];
    const f = get[k] || (r => r[k]);
    return rows.slice().sort((a, b) => {
      let x = f(a), y = f(b);
      if (x == null || x === '') x = d > 0 ? Infinity : -Infinity;
      if (y == null || y === '') y = d > 0 ? Infinity : -Infinity;
      if (typeof x === 'string' && typeof y === 'string') return x.localeCompare(y) * d;
      return (x > y ? 1 : x < y ? -1 : 0) * d;
    });
  }
  const has = (q, ...vals) => !q || vals.some(v => String(v ?? '').toLowerCase().includes(q.toLowerCase()));
  const regionOf = o => (o.region || regionBy[o.store_id]) === 'south' ? 'south' : 'north';

  /* ================================================================ charts */
  function niceStep(max) {
    const raw = max / 4, p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    return [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw);
  }
  function roundTop(x, y, w, h, r) {
    r = Math.max(0, Math.min(r, w / 2, h));
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  }

  // Invoiced value per month: one series, so the title names it and there is no legend. Click a month to list its orders.
  function monthBars(rows) {
    const W = 560, H = 210, L = 46, B = 24, T = 18;
    const max = Math.max(...rows.map(r => r.invoiced), 1), step = niceStep(max), top = Math.ceil(max / step) * step;
    const bw = (W - L - 8) / rows.length, y = v => T + (H - T - B) * (1 - v / top);
    let g = '';
    for (let v = 0; v <= top; v += step)
      g += `<line class="gridline" x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v >= 1000 ? v / 1000 + 'k' : v}</text>`;
    const best = rows.reduce((a, r) => r.invoiced > a.invoiced ? r : a, rows[0]);
    rows.forEach((r, i) => {
      const x = L + i * bw + 4, w = bw - 8, m = new Date(r.month + '-01T00:00:00');
      const label = m.toLocaleString(LOC(), { month: 'short' });
      const t = `<b>${label} ${m.getFullYear()}${i === rows.length - 1 ? ' (to date)' : ''}</b><br>Invoiced ${money(r.invoiced)}<br>Paid so far ${money(r.paid)}<br>${r.orders} invoices<br><span class='muted'>Click to list them</span>`;
      g += `<g class="hit" data-go="orders" data-set="${jattr({ month: r.month, state: 'all' })}" data-tip="${esc(t)}">
        <rect x="${x - 3}" y="${T}" width="${w + 6}" height="${H - T - B}" fill="transparent"/>
        <path class="bar" d="${roundTop(x, y(r.invoiced), w, y(0) - y(r.invoiced), 4)}" fill="var(${r === best ? '--ramp-650' : '--ramp-350'})"/></g>`;
      g += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${label}</text>`;
    });
    [...new Set([best, rows[rows.length - 1]])].forEach(r => {
      const i = rows.indexOf(r), x = L + i * bw + bw / 2;
      g += `<text class="val" x="${x}" y="${y(r.invoiced) - 5}" text-anchor="middle">${money(r.invoiced)}</text>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Invoiced value by month">${g}</svg>`;
  }

  // Horizontal bars for an ordered set: one hue, darker as it goes on. Each bar is also a filter.
  function ordinalBars(items, fmt) {
    const max = Math.max(...items.map(i => i.value), 1);
    const ramp = ['--ramp-250', '--ramp-350', '--ramp-450', '--ramp-550', '--ramp-650'];
    return `<div class="obars">` + items.map((it, i) => {
      const pct = Math.max(it.value / max * 100, it.value ? 2 : 0);
      const c = ramp[Math.round(i * (ramp.length - 1) / Math.max(items.length - 1, 1))];
      return `<button class="obar${it.on ? ' on' : ''}" ${it.attrs || ''}>
        <span class="ol">${esc(it.label)}</span><span class="track"><span style="width:${pct}%;background:var(${c})"></span></span>
        <span class="ov">${esc(fmt(it.value))}</span></button>`;
    }).join('') + `</div>`;
  }

  // On hand over time per warehouse: two series, so a legend; hover shows both values for the day.
  function stockLines(series) {
    const W = 560, H = 190, L = 40, B = 22, T = 10, R = 8;
    const whs = Object.keys(series), days = series[whs[0]];
    const max = Math.max(1, ...whs.flatMap(w => series[w].map(p => p[1]))), step = niceStep(max), top = Math.ceil(max / step) * step;
    const x = i => L + (W - L - R) * i / (days.length - 1), y = v => T + (H - T - B) * (1 - Math.max(v, 0) / top);
    let g = '';
    for (let v = 0; v <= top; v += step) g += `<line class="gridline" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    days.forEach((d, i) => { if (d[0].endsWith('-01')) g += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle">${new Date(d[0] + 'T00:00:00').toLocaleString(LOC(), { month: 'short' })}</text>`; });
    const col = ['var(--series-1)', 'var(--series-2)'];
    whs.forEach((w, k) => {
      g += `<path d="${series[w].map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(p[1]).toFixed(1)).join('')}" fill="none" stroke="${col[k]}" stroke-width="2" stroke-linejoin="round"/>`;
      g += `<circle cx="${x(days.length - 1)}" cy="${y(series[w][days.length - 1][1])}" r="3.5" fill="${col[k]}"/>`;
    });
    g += `<line class="cross" x1="0" x2="0" y1="${T}" y2="${H - B}" visibility="hidden"/>`;
    g += `<rect class="hover" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent"/>`;
    const legend = `<div class="legend">${whs.map((w, k) => `<span><i style="background:${col[k]}"></i>${w}</span>`).join('')}</div>`;
    return legend + `<svg class="lines" viewBox="0 0 ${W} ${H}" width="100%" data-l="${L}" data-w="${W - L - R}" data-n="${days.length}">${g}</svg>`;
  }
  function bindLines(root, series) {
    const svg = $('svg.lines', root); if (!svg) return;
    const whs = Object.keys(series), n = +svg.dataset.n, L = +svg.dataset.l, W = +svg.dataset.w;
    const cross = $('.cross', svg), hover = $('.hover', svg);
    hover.addEventListener('mousemove', e => {
      const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
      const p = pt.matrixTransform(svg.getScreenCTM().inverse());
      const i = Math.max(0, Math.min(n - 1, Math.round((p.x - L) / W * (n - 1))));
      const cx = L + W * i / (n - 1);
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      showTip(e, `<b>${short(series[whs[0]][i][0])}</b>` + whs.map(w => `<br>${w}: ${series[w][i][1]}`).join(''));
    });
    hover.addEventListener('mouseleave', () => { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; });
  }

  function stockStatus(s) {
    if (s === 'out') return '<span class="status bad">Out</span>';
    if (s === 'urgent') return '<span class="status bad">Under a week</span>';
    if (s === 'low') return '<span class="status serious">Under two weeks</span>';
    return '<span class="status good">OK</span>';
  }
  function stateChip(o) {
    if (o.state === 'cancelled') return '<span class="chip">Cancelled</span>';
    if (o.state === 'delivered') return '<span class="status good">Delivered</span>';
    return `<span class="chip st-${o.state}">${STATE_LABEL[o.state]}</span>`;
  }
  function stageChip(s) { return `<span class="chip stage-${s}">${s}</span>`; }
  const owedOf = o => o.invoice_status === 'authorised' && o.state !== 'cancelled' ? Math.max(0, o.total - o.paid) : 0;
  const overdueOf = o => owedOf(o) > 0.005 && o.due < data.today;
  function flags(o) {
    const f = [];
    if (o.hold) f.push(`<span class="status warn">${HOLD_LABEL[o.hold] || o.hold}</span>`);
    if (o.stuck) f.push('<span class="status bad">Stuck at 3PL</span>');
    if (o.invoice_status === 'draft') f.push('<span class="chip">draft invoice</span>');
    return f.join(' ');
  }
  function kpi(label, value, note, go, set, alert) {
    return `<button class="kpi${alert ? ' alert' : ''}" data-go="${go}" data-set="${jattr(set || {})}">
      <div class="label">${esc(label)}</div><div class="value">${esc(value)}</div><div class="note">${esc(note || '')}</div></button>`;
  }

  /* ================================================================ views */
  const views = {
    overview() {
      const k = data.kpis, a = data.agent.last30;
      const auto = (a.read || 0) + (a.free || 0), asked = (a.approved || 0) + (a.denied || 0) + (a.timed_out || 0);
      const low = data.stock.filter(s => s.status !== 'ok').sort((x, y) => (x.cover_days ?? 999) - (y.cover_days ?? 999));
      const q = queueItems(), shown = qAll ? q : q.slice(0, 6);
      const day = new Date(data.today + 'T00:00:00').toLocaleDateString(LOC(), { weekday: 'long', day: 'numeric', month: 'long' });
      const ramp = ['--ramp-250', '--ramp-350', '--ramp-450', '--ramp-550', '--ramp-650'];
      return `
      <header class="page-head"><div class="t"><div class="eyebrow">${esc(day)}</div>
        <h1>${q.length ? `${q.length} thing${q.length === 1 ? '' : 's'} need${q.length === 1 ? 's' : ''} a person today` : 'Nothing needs a person right now'}</h1></div>
        ${search('overview', 'Search orders, shops, SKUs')}</header>
      ${F.overview.q ? globalResults(F.overview.q) : ''}
      <div class="strip">
        ${kpi('Open orders', k.open_orders, `${k.on_hold} on hold · ${k.stuck} stuck`, 'pipeline', { flag: 'all' })}
        ${kpi('Invoiced, 30 days', money(k.revenue_30d), 'incl GST', 'orders', { state: 'all', month: '' })}
        ${kpi('Owed to us', money(k.owed), `${money(k.overdue)} overdue`, 'receivables', { bucket: 'all' }, k.overdue > 0)}
        ${kpi('Lines running low', k.low_stock, 'under 14 days of cover', 'stock', { status: 'low' })}
        ${kpi('Agent, 30 days', auto + asked, `${asked} asked a person · ${a.blocked || 0} blocked`, 'agent', { tier: 'all' })}
      </div>
      <section class="queue" aria-label="Needs a person">
        <div class="queue-head"><h2>Needs a person</h2><span>Anything that moves goods or money waits here for a yes. The buttons go through the same gate as the agent.</span></div>
        ${queueRows(q, shown) || '<div class="queue-empty">All clear.</div>'}
        ${q.length > 6 ? `<button class="queue-foot" data-qall>${qAll ? 'Show fewer' : `Show all ${q.length} &rarr;`}</button>` : ''}
      </section>
      <div class="grid two">
        <div class="card"><h3>Invoiced by month</h3><div class="sub">Incl GST. Click a month to list its orders.</div>${monthBars(data.revenue)}</div>
        <div class="card"><h3>Where the ${k.open_orders} open orders are</h3><div class="sub">From the accounting system and the 3PL, never typed in. Click a stage.</div>
          <div class="stagebar">${OPEN.map((s, i) => `<button style="flex:${data.pipeline[s] || 0};background:var(${ramp[i]})" aria-label="${STATE_LABEL[s]}: ${data.pipeline[s] || 0}" data-tip="<b>${STATE_LABEL[s]}</b><br>${data.pipeline[s] || 0} orders" data-go="orders" data-set="${jattr({ state: s, month: '' })}"></button>`).join('')}</div>
          <div class="stagenums">${OPEN.map(s => `<button data-go="orders" data-set="${jattr({ state: s, month: '' })}"><b>${data.pipeline[s] || 0}</b><span>${STATE_LABEL[s]}</span></button>`).join('')}</div>
          <div class="sub" style="margin:14px 0 0">Holds are flags on top of a stage, so the work goes on around them.</div>
        </div>
        <div class="card"><h3>Restock first</h3><div class="sub">Days of cover = on hand / last 30 days' sales; the worse warehouse counts.</div>
          <table class="rows"><thead><tr><th>SKU</th><th>Product</th><th class="num">AKL</th><th class="num">CHC</th><th>Cover</th></tr></thead><tbody>
          ${low.slice(0, 6).map(s => `<tr data-open="sku:${s.sku}"><td>${s.sku}</td><td>${esc(s.name.replace('Southfield ', ''))}</td><td class="num">${s.warehouses.Auckland.on_hand}</td><td class="num">${s.warehouses.Christchurch.on_hand}</td><td>${stockStatus(s.status)}</td></tr>`).join('') || '<tr><td colspan="5">Nothing low.</td></tr>'}
          </tbody></table></div>
        <div class="card"><h3>What happened last</h3><div class="sub">Every command the agent or a person ran, and who said yes.</div>${agentTable(data.agent.recent.slice(0, 6))}</div>
      </div>`;
    },

    pipeline() {
      const f = F.pipeline;
      const flagged = o => f.flag === 'all' || (f.flag === 'hold' && o.hold) || (f.flag === 'stuck' && o.stuck) ||
        (f.flag === 'draft' && o.invoice_status === 'draft') || (f.flag === 'ready' && isReady(o));
      const rows = data.open_orders.filter(o => flagged(o) && (f.region === 'all' || regionOf(o) === f.region) &&
        has(f.q, o.invoice, o.id, o.customer, o.suburb));
      const n = fn => data.open_orders.filter(fn).length;
      const lanes = OPEN.map(st => {
        const os = rows.filter(o => o.state === st);
        return `<div class="lane"><h4><span>${STATE_LABEL[st]}</span><span>${os.length}</span></h4>${os.map(ocard).join('') || '<div class="empty-lane">Nothing here</div>'}</div>`;
      }).join('');
      return toolbar(search('pipeline', 'Search shop, invoice, suburb'),
        seg('pipeline', 'flag', [['all', 'All'], ['draft', 'Draft invoice', n(o => o.invoice_status === 'draft')],
          ['ready', 'Ready to send', n(isReady)], ['hold', 'On hold', n(o => o.hold)], ['stuck', 'Stuck', n(o => o.stuck)]]),
        seg('pipeline', 'region', [['all', 'Everywhere'], ['north', 'North Island'], ['south', 'South Island']]),
        count(rows.length, data.open_orders.length, 'open orders')) +
        `<div class="hint">A stage comes from the accounting system and the 3PL, never typed in. Click a card for the whole order; its button does the next step, through the same approval gate as the agent.</div>
        <div class="lanes">${lanes}</div>`;
    },

    orders() {
      const f = F.orders;
      let rows = data.orders.filter(o =>
        (f.state === 'all' || (f.state === 'open' ? OPEN.includes(o.state) : o.state === f.state || (f.state === 'shipped' && o.state === 'partially_shipped'))) &&
        (f.pay === 'all' || (f.pay === 'unpaid' && owedOf(o) > 0.005) || (f.pay === 'overdue' && overdueOf(o)) ||
          (f.pay === 'paid' && o.invoice_status === 'authorised' && owedOf(o) <= 0.005) || (f.pay === 'draft' && o.invoice_status === 'draft')) &&
        (f.region === 'all' || regionOf(o) === f.region) && (!f.month || o.created.startsWith(f.month)) &&
        has(f.q, o.invoice, o.id, o.customer, o.suburb));
      rows = sorted('orders', rows, { owed: owedOf });
      const total = rows.reduce((s, o) => s + (o.state === 'cancelled' ? 0 : o.total), 0), owed = rows.reduce((s, o) => s + owedOf(o), 0);
      const monthLabel = f.month ? new Date(f.month + '-01T00:00:00').toLocaleString(LOC(), { month: 'long', year: 'numeric' }) : '';
      return toolbar(search('orders', 'Search invoice, order, shop, suburb'),
        seg('orders', 'state', [['open', 'Open'], ['received', 'Received'], ['invoiced', 'Invoiced'], ['at_3pl', 'At 3PL'], ['shipped', 'Shipped'], ['delivered', 'Delivered'], ['cancelled', 'Cancelled'], ['all', 'All']]),
        seg('orders', 'pay', [['all', 'Any payment'], ['draft', 'Draft'], ['unpaid', 'Unpaid'], ['overdue', 'Overdue'], ['paid', 'Paid']]),
        seg('orders', 'region', [['all', 'Everywhere'], ['north', 'North'], ['south', 'South']]),
        chipFilter('orders', 'month', monthLabel),
        count(rows.length, data.orders.length, 'orders')) +
        `<div class="card"><div class="sumline">${money(total)} invoiced &middot; ${money(owed)} still owed, in this list</div>
        <table class="rows"><thead><tr>${th('orders', 'created', 'Date')}${th('orders', 'invoice', 'Invoice')}${th('orders', 'customer', 'Shop')}
        ${th('orders', 'suburb', 'Suburb')}${th('orders', 'state', 'Stage')}<th>Flags</th>${th('orders', 'total', 'Total', 'num')}${th('orders', 'owed', 'Owed', 'num')}${th('orders', 'due', 'Due')}</tr></thead><tbody>
        ${rows.slice(0, 250).map(o => `<tr data-open="order:${o.id}" class="${changed.has(o.id) ? 'flash' : ''}">
          <td class="nowrap">${short(o.created)}</td><td><b>${esc(o.invoice || '-')}</b><div class="sub2">${o.id}</div></td><td>${esc(o.customer)}</td><td>${esc(o.suburb)}</td>
          <td>${stateChip(o)}</td><td>${flags(o)}</td><td class="num">${money2(o.total)}</td>
          <td class="num">${owedOf(o) > 0.005 ? (overdueOf(o) ? `<span class="status bad">${money2(owedOf(o))}</span>` : money2(owedOf(o))) : '-'}</td>
          <td class="nowrap">${o.invoice_status === 'authorised' ? short(o.due) : '-'}</td></tr>`).join('') || '<tr><td colspan="9" class="empty">No orders match. Clear a filter.</td></tr>'}
        </tbody></table>${rows.length > 250 ? `<div class="sub2" style="padding:8px">Showing the first 250. Narrow it with a filter.</div>` : ''}</div>`;
    },

    stores() {
      const rows = sorted('stores', storeRows());
      const n = fn => data.stores.filter(fn).length;
      const reps = [...new Set(data.stores.map(s => s.rep).filter(Boolean))].sort();
      return toolbar(search('stores', 'Search shop, suburb, city'),
        seg('stores', 'stage', [['all', 'All'], ['active', 'Customers', n(s => s.stage === 'active')], ['prospect', 'Prospects', n(isProspect)], ['lapsed', 'Lapsed', n(s => s.stage === 'lapsed')]]),
        seg('stores', 'region', [['all', 'Everywhere'], ['auckland', 'Auckland'], ['other', 'Rest of North'], ['south', 'South']]),
        seg('stores', 'rep', [['all', 'Any rep'], ...reps.map(r => [r, r]), ['none', 'No rep']]),
        count(rows.length, data.stores.length, 'stores')) +
        `<div class="card"><div class="legend"><span><i style="background:var(--series-1)"></i>Customer (size = lifetime spend)</span><span><i style="background:var(--series-2)"></i>Prospect</span><span><i style="background:var(--series-3)"></i>Lapsed</span><span class="muted">Real suburbs, invented shops. Hover or click a pin.</span></div>
        <div id="map-slot"></div></div>
        <div class="card" style="margin-top:12px"><table class="rows"><thead><tr>${th('stores', 'name', 'Store')}${th('stores', 'suburb', 'Suburb')}${th('stores', 'stage', 'Stage')}
        ${th('stores', 'grade', 'Grade')}<th>Pays</th>${th('stores', 'rep', 'Rep')}${th('stores', 'lifetime', 'Lifetime', 'num')}${th('stores', 'overdue', 'Overdue', 'num')}${th('stores', 'last_order', 'Last order')}</tr></thead><tbody>
        ${rows.map(s => `<tr data-open="store:${s.id}"><td><b>${esc(s.name)}</b></td><td>${esc(s.suburb)}<div class="sub2">${esc(s.city)}</div></td><td>${stageChip(s.stage)}</td><td>${s.grade || '-'}</td>
          <td>${PAY_LABEL[s.pay_class] || '-'}</td><td>${esc(s.rep || '-')}</td><td class="num">${money(s.lifetime)}</td>
          <td class="num">${s.overdue ? `<span class="status bad">${money(s.overdue)}</span>` : '-'}</td><td class="nowrap">${short(s.last_order)}</td></tr>`).join('') || '<tr><td colspan="9" class="empty">No stores match.</td></tr>'}
        </tbody></table></div>`;
    },

    stock() {
      const f = F.stock;
      let rows = data.stock.filter(s => (f.line === 'all' || s.line === f.line) &&
        (f.status === 'all' || (f.status === 'low' ? s.status !== 'ok' : s.status === 'ok')) && has(f.q, s.sku, s.name, s.flavour));
      rows = sorted('stock', rows, { akl: s => s.warehouses.Auckland.on_hand, chc: s => s.warehouses.Christchurch.on_hand,
        sold: s => s.warehouses.Auckland.sold30 + s.warehouses.Christchurch.sold30 });
      const cov = c => c == null ? '-' : c + 'd';
      return toolbar(search('stock', 'Search SKU, product, flavour'),
        seg('stock', 'line', [['all', 'All lines'], ['sparkling', 'Sparkling'], ['snacks', 'Snacks'], ['equipment', 'Equipment']]),
        seg('stock', 'status', [['all', 'Any cover'], ['low', 'Needs restock', data.stock.filter(s => s.status !== 'ok').length], ['ok', 'OK']]),
        count(rows.length, data.stock.length, 'lines')) +
        `<div class="card"><div class="sub">On hand is always the sum of the stock ledger's movements; a number is never typed over. Click a line for its history, its buyers and to record a count.</div>
        <table class="rows"><thead><tr>${th('stock', 'sku', 'SKU')}${th('stock', 'name', 'Product')}${th('stock', 'akl', 'Auckland', 'num')}<th class="num">cover</th>
        ${th('stock', 'chc', 'Christchurch', 'num')}<th class="num">cover</th>${th('stock', 'sold', 'Sold 30d', 'num')}${th('stock', 'cover_days', 'Status')}</tr></thead><tbody>
        ${rows.map(s => { const a = s.warehouses.Auckland, c = s.warehouses.Christchurch; return `<tr data-open="sku:${s.sku}"><td>${s.sku}</td><td>${esc(s.name.replace('Southfield ', ''))}</td>
          <td class="num">${a.on_hand}</td><td class="num muted">${cov(a.cover_days)}</td><td class="num">${c.on_hand}</td><td class="num muted">${cov(c.cover_days)}</td>
          <td class="num">${a.sold30 + c.sold30}</td><td>${stockStatus(s.status)}</td></tr>`; }).join('') || '<tr><td colspan="8" class="empty">No lines match.</td></tr>'}
        </tbody></table></div>`;
    },

    receivables() {
      const f = F.receivables, ag = data.aging;
      const late = r => Math.round((new Date(data.today) - new Date(r.oldest_due)) / 864e5);
      const bucketOf = r => r.overdue <= 0.005 ? 'current' : late(r) <= 30 ? '1-30' : late(r) <= 60 ? '31-60' : '60+';
      let rows = data.receivables.filter(r => (f.bucket === 'all' || bucketOf(r) === f.bucket) && (f.pay === 'all' || r.pay_class === f.pay) && has(f.q, r.name, r.suburb));
      rows = sorted('receivables', rows);
      const B = [['current', 'Not due yet'], ['1-30', '1-30 days late'], ['31-60', '31-60 days late'], ['60+', 'Over 60 days']];
      return `<div class="grid two">
        <div class="card"><h3>Owed, by how late</h3><div class="sub">Approved invoices not fully paid, by days past due (20th of the next month). Click to filter.</div>
          ${ordinalBars(B.map(([k, l]) => ({ label: l, value: ag[k], on: f.bucket === k, attrs: `data-f="receivables.bucket" data-v="${f.bucket === k ? 'all' : k}"` })), money)}</div>
        <div class="card"><h3>Four kinds of payer</h3><div class="sub">Chasing differs by kind: consignment is settled monthly for what sold, not chased. Click to filter.</div>
          ${ordinalBars(Object.entries(PAY_LABEL).map(([k, l]) => ({ label: l, on: f.pay === k, attrs: `data-f="receivables.pay" data-v="${f.pay === k ? 'all' : k}"`,
            value: data.receivables.filter(r => r.pay_class === k).reduce((s, r) => s + r.owed, 0) })), money)}</div>
      </div>` + toolbar(search('receivables', 'Search shop or suburb'),
        f.bucket !== 'all' ? chipFilter('receivables', 'bucket', B.find(b => b[0] === f.bucket)[1], 'all') : '',
        f.pay !== 'all' ? chipFilter('receivables', 'pay', PAY_LABEL[f.pay], 'all') : '',
        count(rows.length, data.receivables.length, 'shops owing')) +
        `<div class="card"><table class="rows"><thead><tr>${th('receivables', 'name', 'Shop')}<th>Pays</th>${th('receivables', 'invoices', 'Invoices', 'num')}
        ${th('receivables', 'owed', 'Owed', 'num')}${th('receivables', 'overdue', 'Overdue', 'num')}${th('receivables', 'oldest_due', 'Oldest due')}<th></th></tr></thead><tbody>
        ${rows.map(r => `<tr data-open="store:${r.store_id}"><td><b>${esc(r.name)}</b><div class="sub2">${esc(r.suburb)}</div></td><td>${PAY_LABEL[r.pay_class] || '-'}</td><td class="num">${r.invoices}</td>
          <td class="num">${money2(r.owed)}</td><td class="num">${r.overdue > 0.005 ? `<span class="status bad">${money2(r.overdue)}</span>` : '-'}</td><td class="nowrap">${short(r.oldest_due)}${r.overdue > 0.005 ? `<div class="sub2">${late(r)} days late</div>` : ''}</td>
          <td>${r.overdue > 0.005 && r.pay_class !== 'consignment' ? `<button class="mini" data-ask="What does ${esc(r.name)} owe us?">Ask agent</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="7" class="empty">Nobody matches.</td></tr>'}
        </tbody></table></div>`;
    },

    agent() {
      const f = F.agent, a = data.agent.last30, w = data.agent.median_wait_seconds;
      const out = e => (e.tier === 'approve' || e.tier === 'block') ? e.outcome : e.tier;
      const rows = data.agent.recent.filter(e => (f.tier === 'all' || out(e) === f.tier || (f.tier === 'denied' && out(e) === 'timed_out')) &&
        (f.who === 'all' || (f.who === 'person' ? e.actor === 'person' : e.actor !== 'person')) && has(f.q, e.command, e.by_who, e.order_id));
      return `<div class="strip">
        ${kpi('Ran without asking', (a.read || 0) + (a.free || 0), 'reads and low-risk writes', 'agent', { tier: 'free' })}
        ${kpi('Approved by a person', a.approved || 0, w ? 'median wait ' + Math.round(w / 60) + ' min' : '', 'agent', { tier: 'approved' })}
        ${kpi('Denied', a.denied || 0, 'stopped and asked instead', 'agent', { tier: 'denied' })}
        ${kpi('Blocked by the gate', a.blocked || 0, 'never ran', 'agent', { tier: 'blocked' }, (a.blocked || 0) > 0)}
      </div>
      <div class="card"><h3>The approval gate</h3><div class="sub">Every command is classified before it runs (ops/policy.py): read, free, approve or block. A draft invoice runs at once because a person still approves the invoice; anything that moves goods or money waits for Allow, every time. The buttons on this dashboard go through the same gate.</div></div>` +
        toolbar(search('agent', 'Search command, person, order'),
          seg('agent', 'tier', [['all', 'All'], ['read', 'Read'], ['free', 'Ran, no button'], ['approved', 'Approved'], ['denied', 'Denied'], ['blocked', 'Blocked']]),
          seg('agent', 'who', [['all', 'Anyone'], ['agent', 'Agent'], ['person', 'Dashboard']]),
          count(rows.length, data.agent.recent.length, 'commands')) +
        `<div class="card">${agentTable(rows.slice(0, 200))}</div>`;
    },
  };

  const isReady = o => o.state === 'invoiced' && o.invoice_status === 'authorised' && !o.hold;
  const isProspect = s => ['lead', 'contacted', 'sampled'].includes(s.stage);
  function storeRows() {
    const f = F.stores;
    return data.stores.filter(s => (f.stage === 'all' || s.stage === f.stage || (f.stage === 'prospect' && isProspect(s))) &&
      (f.rep === 'all' || (s.rep || 'none') === f.rep) && (f.region === 'all' || s.region === f.region) && has(f.q, s.name, s.suburb, s.city, s.id));
  }

  /* ---------------------------------------------------------------- the "needs a person" queue */
  let qAll = false;
  function queueItems() {
    const items = [];
    const lines = o => o.lines.length + ' line' + (o.lines.length === 1 ? '' : 's');
    data.open_orders.filter(o => o.invoice_status === 'draft').forEach(o => items.push({
      tag: 'Approve', open: 'order:' + o.id, title: `${o.invoice} · ${o.customer}`, amount: o.total,
      sub: `Draft from ${o.requested_by ? o.requested_by + "'s" : 'a'} request · ${lines(o)} · ${o.suburb}`,
      btn: `<button class="btn pri" data-cmd="ops invoice approve ${esc(o.invoice)}">Approve</button>` }));
    data.open_orders.filter(isReady).forEach(o => items.push({
      tag: 'Send', open: 'order:' + o.id, title: `${o.invoice} · ${o.customer}`, amount: o.total,
      sub: `Approved · ships from ${o.warehouse} by ${o.method} · ${o.suburb}`,
      btn: `<button class="btn pri" data-cmd="ops wms send ${esc(o.invoice)}">Send to 3PL</button>` }));
    data.open_orders.filter(o => o.stuck).forEach(o => items.push({
      tag: 'Stuck', cls: 'bad', open: 'order:' + o.id, title: `${o.invoice || o.id} · ${o.customer}`, amount: o.total,
      sub: `At the 3PL more than two days, not picked${o.consignment ? ' · ' + o.consignment : ''}`,
      btn: `<button class="btn" data-ask="What's happening with ${esc(o.invoice || o.id)} at the 3PL?">Ask agent</button>` }));
    data.open_orders.filter(o => o.hold).forEach(o => items.push({
      tag: 'On hold', cls: 'warn', open: 'order:' + o.id, title: `${o.invoice || o.id} · ${o.customer}`, amount: o.total,
      sub: `${HOLD_LABEL[o.hold] || o.hold}${o.hold_note ? ': ' + o.hold_note : ''}`,
      btn: `<button class="btn" data-open="order:${o.id}">Review</button>` }));
    data.receivables.filter(r => r.overdue > 0.005 && r.pay_class !== 'consignment').slice(0, 3).forEach(r => {
      const late = Math.round((new Date(data.today) - new Date(r.oldest_due)) / 864e5);
      items.push({ tag: 'Overdue', cls: 'bad', open: 'store:' + r.store_id, title: `${r.name} · ${r.invoices} invoice${r.invoices === 1 ? '' : 's'}`,
        amount: r.overdue, sub: `${PAY_LABEL[r.pay_class] || 'Customer'} · oldest due ${short(r.oldest_due)}, ${late} days late`,
        btn: `<button class="btn" data-ask="What does ${esc(r.name)} owe us?">Ask agent</button>` });
    });
    data.stock.filter(s => s.status === 'out').forEach(s => items.push({
      tag: 'Restock', cls: 'warn', open: 'sku:' + s.sku, title: `${s.sku} · ${s.name.replace('Southfield ', '')}`, amount: null,
      sub: Object.entries(s.warehouses).map(([w, v]) => `${w} ${v.on_hand}`).join(' · ') + ` · ${s.warehouses.Auckland.sold30 + s.warehouses.Christchurch.sold30} sold in 30 days`,
      btn: `<button class="btn" data-open="sku:${s.sku}">Open</button>` }));
    return items;
  }
  function qrow(it) {
    const t = qTrans.get(it.open), fresh = t && Date.now() - t.at < Q_HOLD;
    const sub = !fresh ? `<span>${esc(it.sub)}</span>`
      : t.from ? `<span class="qchg"><span class="qmini ${t.fromCls || ''}">${t.from}</span><span class="qarrow">&rarr;</span><span class="qmini ${it.cls || ''}">${it.tag}</span> <span>${esc(qWho(t))}</span></span>`
      : `<span class="qchg"><span class="qmini">New</span> <span>${esc(qWho(t))}</span></span>`;
    return `<div class="qrow${fresh ? ' changed' : ''}" data-open="${it.open}" data-key="${it.open}"><span class="qtag ${it.cls || ''}">${it.tag}</span>
      <div class="qmain"><b>${esc(it.title)}</b>${sub}</div>
      <span class="qamt">${it.amount == null ? '' : money2(it.amount)}</span>${it.btn}</div>`;
  }
  function qghost(g) {
    return `<div class="qrow gone" data-key="${g.item.open}" aria-hidden="true"><span class="qtag done">${g.tag}</span>
      <div class="qmain"><b>${esc(g.item.title)}</b><span class="qchg"><span class="qmini ${g.item.cls || ''}">${g.item.tag}</span><span class="qarrow">&rarr;</span><span class="qmini done">${g.tag}</span> <span>${esc(g.text)}</span></span></div>
      <span class="qamt">${g.item.amount == null ? '' : money2(g.item.amount)}</span><span class="qdone">&#10003; Done</span></div>`;
  }

  // The queue explains its own changes. When a refresh moves an order to another step, the row
  // says where it came from ("On hold -> Send") and slides to its new place; a row that no longer
  // needs a person stays a few seconds marked done, in its old place, then folds away. Nothing
  // vanishes in one place and turns up in another without a trace.
  let qPrev = null;
  const qTrans = new Map(), qGone = new Map(), Q_HOLD = 15000, Q_GONE = 6000;
  const qWho = t => (t.by === 'agent' ? 'by the agent' : t.by === 'you' ? 'by you' : 'updated') + ', just now';
  function qDone(key) {
    const [kind, id] = key.split(':'), o = kind === 'order' && data.orders.find(x => x.id === id);
    if (!o) return { tag: 'Resolved', text: 'no longer needs a person' };
    const text = { at_3pl: 'sent to the 3PL', partially_shipped: 'part shipped', shipped: 'shipped', delivered: 'delivered', cancelled: 'cancelled' }[o.state];
    return { tag: o.state === 'cancelled' ? 'Cancelled' : STATE_LABEL[o.state], text: text || 'no longer needs a person' };
  }
  function trackQueue() {
    const now = Date.now(), items = queueItems(), by = qLastActor;
    qLastActor = null;
    if (qPrev) {
      const before = new Map(qPrev.map((p, i) => [p.open, { ...p, idx: i }])), keys = new Set(items.map(i => i.open));
      items.forEach(it => {
        const p = before.get(it.open);
        if (!p) qTrans.set(it.open, { from: null, at: now, by });
        else if (p.tag !== it.tag) qTrans.set(it.open, { from: p.tag, fromCls: p.cls, at: now, by });
      });
      qPrev.forEach((p, i) => { if (!keys.has(p.open)) qGone.set(p.open, { item: p, idx: i, at: now, ...qDone(p.open) }); });
      setTimeout(() => { if (view === 'overview') render(); }, Q_GONE + 50);
      setTimeout(() => { if (view === 'overview') render(); }, Q_HOLD + 50);
    }
    for (const [k, t] of qTrans) if (now - t.at > Q_HOLD) qTrans.delete(k);
    qPrev = items;
  }
  let qLastActor = null;
  // The rows that leave stay where they were for a moment; the rest slide from their old place.
  function queueRows(q, shown) {
    const now = Date.now(), rows = shown.map(qrow);
    for (const [k, g] of qGone) {
      if (now - g.at > Q_GONE) { qGone.delete(k); continue; }
      rows.splice(Math.min(g.idx, rows.length), 0, qghost(g));
    }
    return rows.join('');
  }
  function flipQueue(before) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    $$('.queue .qrow[data-key]').forEach(el => {
      const old = before.get(el.dataset.key);
      if (old == null) return;
      const dy = old - el.getBoundingClientRect().top;
      if (Math.abs(dy) > 2) el.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 450, easing: 'cubic-bezier(.2,.7,.2,1)' });
    });
  }

  // One search box on Today that finds orders, shops and SKUs at once.
  function globalResults(q) {
    const os = data.orders.filter(o => has(q, o.invoice, o.id, o.customer)).slice(0, 5);
    const ss = data.stores.filter(s => has(q, s.name, s.suburb, s.id)).slice(0, 5);
    const ks = data.stock.filter(s => has(q, s.sku, s.name, s.flavour)).slice(0, 5);
    if (!os.length && !ss.length && !ks.length) return '<div class="card" style="margin-bottom:16px"><div class="empty">Nothing matches.</div></div>';
    return `<div class="card" style="margin-bottom:16px"><table class="rows"><tbody>
      ${os.map(o => `<tr data-open="order:${o.id}"><td><span class="chip">Order</span></td><td><b>${esc(o.invoice || o.id)}</b> ${esc(o.customer)}</td><td>${stateChip(o)}</td><td class="num">${money2(o.total)}</td></tr>`).join('')}
      ${ss.map(s => `<tr data-open="store:${s.id}"><td><span class="chip">Shop</span></td><td><b>${esc(s.name)}</b> <span class="muted">${esc(s.suburb)}</span></td><td>${stageChip(s.stage)}</td><td class="num">${money(s.lifetime)}</td></tr>`).join('')}
      ${ks.map(s => `<tr data-open="sku:${s.sku}"><td><span class="chip">SKU</span></td><td><b>${s.sku}</b> ${esc(s.name.replace('Southfield ', ''))}</td><td>${stockStatus(s.status)}</td><td class="num"></td></tr>`).join('')}
      </tbody></table></div>`;
  }

  const TITLES = { pipeline: ['Pipeline', 'Every open order, by stage'], orders: ['Orders', 'Every order since June'],
    stores: ['Stores', 'The shop network'], stock: ['Stock', 'Cover by warehouse'], receivables: ['Money owed', 'Who owes what, and how late'],
    agent: ['Approval log', 'What ran, and who said yes'] };

  function nextStep(o) {
    const ref = o.invoice || o.id;
    if (o.state === 'received' && !o.invoice) return { label: 'Draft invoice', cmd: `ops invoice draft --order ${o.id}` };
    if (o.invoice_status === 'draft') return { label: 'Approve invoice', cmd: `ops invoice approve ${ref}` };
    if (o.hold) return { label: 'Release hold', cmd: `ops orders unhold ${ref}` };
    if (o.state === 'invoiced') return { label: 'Send to 3PL', cmd: `ops wms send ${ref}` };
    if (o.state === 'at_3pl' || o.state === 'partially_shipped') return { label: 'Mark shipped', cmd: `ops orders shipped ${ref}` };
    if (o.state === 'shipped') return { label: 'Mark delivered', cmd: `ops orders delivered ${ref}` };
    return null;
  }

  function ocard(o) {
    const n = nextStep(o);
    return `<div class="ocard${changed.has(o.id) ? ' flash' : ''}${o.stuck ? ' stuck' : ''}" data-open="order:${o.id}" data-tip="${esc(o.lines.map(l => `${l.sku} x${l.qty}`).join(', '))}">
      <div class="oc-top"><b>${esc(o.invoice || o.id)}</b><span class="muted">${short(o.created)}</span></div>
      <div class="oc-name">${esc(o.customer)}</div>
      <div class="muted">${esc(o.suburb)} &middot; ${money(o.total)}</div>
      ${o.hold || o.stuck || o.invoice_status === 'draft' ? '<div class="flag">' + flags(o) + '</div>' : ''}
      ${n ? `<button class="mini step" data-cmd="${esc(n.cmd)}">${n.label} &rarr;</button>` : ''}</div>`;
  }

  function agentTable(rows) {
    if (!rows.length) return '<div class="empty">Nothing matches.</div>';
    return `<table class="rows"><thead><tr><th>When</th><th>Command</th><th>Outcome</th><th>By</th></tr></thead><tbody>
      ${rows.map(e => { const t = (e.tier === 'approve' || e.tier === 'block') ? e.outcome : e.tier; return `<tr ${e.order_id ? `data-open="order:${e.order_id}"` : 'class="nolink"'}>
        <td class="nowrap">${short(e.at)} ${esc(e.at.slice(11, 16))}</td><td><code>${esc(e.command)}</code></td>
        <td>${tierBadge(t)}</td><td>${esc(e.by_who || '')}${e.actor === 'person' ? '' : '<div class="sub2">via agent</div>'}</td></tr>`; }).join('')}
      </tbody></table>`;
  }
  function tierBadge(t) {
    const label = { read: 'read', free: 'ran, no button', ran: 'ran', approved: 'approved', denied: 'denied', blocked: 'blocked', timed_out: 'timed out', failed: 'failed' }[t] || t;
    return `<span class="tier ${t === 'timed_out' || t === 'failed' ? 'denied' : t}">${esc(label)}</span>`;
  }

  /* ================================================================ render + map */
  let map = null, mapEl = null, lastFit = '';
  function render() {
    const active = document.activeElement, hadQ = active && active.id === 'q', pos = hadQ ? active.selectionStart : 0;
    const t = TITLES[view];
    const qBefore = new Map($$('.queue .qrow[data-key]').map(el => [el.dataset.key, el.getBoundingClientRect().top]));
    $('#view').innerHTML = (t ? `<header class="page-head"><div class="t"><div class="eyebrow">${t[1]}</div><h1>${t[0]}</h1></div></header>` : '') + views[view]();
    $$('.side button[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === view));
    if (view === 'stores') placeMap();
    if (drawer) $$(`[data-open="${drawer.kind}:${drawer.id}"]`).forEach(x => x.classList.add('sel'));
    if (hadQ && $('#q')) { $('#q').focus(); $('#q').setSelectionRange(pos, pos); }
    if (qBefore.size) flipQueue(qBefore);
  }

  function storeGeo() {
    const color = s => s.stage === 'active' ? css('--series-1') : s.stage === 'lapsed' ? css('--series-3') : css('--series-2');
    const rows = storeRows().filter(s => s.lat);
    return { rows, geo: { type: 'FeatureCollection', features: rows.map(s => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [s.lng, s.lat] },
      properties: { id: s.id, name: s.name, suburb: s.suburb, stage: s.stage, overdue: s.overdue, last: s.last_order || '', color: color(s),
        r: s.stage === 'active' ? 5 + Math.min(6, Math.sqrt(s.lifetime / 300)) : 4.5 } })) } };
  }
  function placeMap() {
    const slot = $('#map-slot');
    if (!window.maplibregl) { slot.innerHTML = '<div class="empty">The map library did not load.</div>'; return; }
    const { rows, geo } = storeGeo();
    if (mapEl) {
      slot.appendChild(mapEl);
      map.resize();
      if (map.getSource('stores')) { map.getSource('stores').setData(geo); fit(rows); }
      return;
    }
    mapEl = document.createElement('div'); mapEl.id = 'map';
    slot.appendChild(mapEl);
    map = new maplibregl.Map({ container: mapEl, style: 'https://tiles.openfreemap.org/styles/positron', center: [174.8, -37.0], zoom: 8.2, attributionControl: { compact: true } });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });
    map.on('load', () => {
      map.addSource('stores', { type: 'geojson', data: storeGeo().geo });
      map.addLayer({ id: 'stores', type: 'circle', source: 'stores', paint: {
        'circle-radius': ['get', 'r'], 'circle-color': ['get', 'color'], 'circle-opacity': 0.9, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.5 } });
      map.on('mouseenter', 'stores', e => {
        map.getCanvas().style.cursor = 'pointer';
        const p = e.features[0].properties;
        pop.setLngLat(e.features[0].geometry.coordinates).setHTML(`<b>${esc(p.name)}</b><br>${esc(p.suburb)} &middot; ${esc(p.stage)}${p.last ? '<br>Last order ' + short(p.last) : ''}${Number(p.overdue) ? '<br><span style="color:#b42324">Overdue ' + money(p.overdue) + '</span>' : ''}`).addTo(map);
      });
      map.on('mouseleave', 'stores', () => { map.getCanvas().style.cursor = ''; pop.remove(); });
      map.on('click', 'stores', e => openDrawer('store', e.features[0].properties.id));
      fit(storeGeo().rows);
    });
  }
  function fit(rows) {
    const key = rows.map(r => r.id).join();
    if (!rows.length || key === lastFit) return;
    lastFit = key;
    const b = new maplibregl.LngLatBounds();
    rows.forEach(s => b.extend([s.lng, s.lat]));
    map.fitBounds(b, { padding: 40, maxZoom: 12, duration: 600 });
  }

  /* ================================================================ drawers */
  async function openDrawer(kind, id, refresh) {
    drawer = { kind, id };
    let d = $('#drawer');
    if (!d) {
      d = document.createElement('aside'); d.id = 'drawer'; d.className = 'drawer'; d.setAttribute('role', 'dialog');
      document.body.querySelector('.layout').appendChild(d);
    }
    if (!refresh) d.innerHTML = '<div class="d-body"><div class="empty">Loading...</div></div>';
    d.classList.add('open');
    const body = await (kind === 'order' ? orderDrawer(id) : kind === 'store' ? storeDrawer(id) : skuDrawer(id));
    if (!drawer || drawer.kind !== kind || drawer.id !== id) return;
    const scroll = refresh && $('.d-body', d) ? $('.d-body', d).scrollTop : 0;
    d.innerHTML = body.html;
    if ($('.d-body', d)) $('.d-body', d).scrollTop = scroll;
    if (body.bind) body.bind(d);
    $$('.sel').forEach(x => x.classList.remove('sel'));
    $$(`.board [data-open="${kind}:${id}"]`).forEach(x => x.classList.add('sel'));
  }
  function closeDrawer() {
    drawer = null;
    const d = $('#drawer'); if (d) d.classList.remove('open');
    $$('.sel').forEach(x => x.classList.remove('sel'));
  }
  function dhead(title, sub, badge) {
    return `<header class="d-head"><div><h2>${title}</h2><div class="sub2">${sub || ''}</div></div><div class="d-tools">${badge || ''}<button class="x" data-close aria-label="Close">&times;</button></div></header>`;
  }
  const notFound = r => ({ html: dhead('Not found') + `<div class="d-body"><div class="empty">${esc(r.error)}</div></div>` });

  async function orderDrawer(id) {
    const r = await api('/api/order/' + encodeURIComponent(id));
    if (r.error) return notFound(r);
    const o = r.order, s = r.store, ref = o.invoice || o.id;
    const done = o.state === 'delivered' || o.state === 'cancelled';
    const steps = ['received', 'invoiced', 'at_3pl', 'shipped', 'delivered'];
    const at = o.state === 'partially_shipped' ? 3 : steps.indexOf(o.state);
    const stepper = o.state === 'cancelled' ? `<div class="banner bad"><b>Cancelled.</b> ${esc(o.cancel_reason || '')}</div>` :
      `<ol class="stepper">${steps.map((st, i) => `<li class="${i < at || o.state === 'delivered' ? 'done' : i === at ? 'now' : ''}">${i === 3 && o.state === 'partially_shipped' ? 'Part shipped' : STATE_LABEL[st]}</li>`).join('')}</ol>`;
    const n = nextStep(o);
    const owed = o.invoice_status === 'authorised' ? Math.max(0, o.total - o.paid) : 0;
    const html = dhead(esc(ref), `${o.id} &middot; asked ${short(o.created)} by ${esc(o.requested_by || '-')} &middot; ${esc(o.method || '')} from ${esc(o.warehouse || '-')}`, stateChip(o)) + `
      <div class="d-body">
        ${stepper}
        ${o.hold ? `<div class="banner warn"><b>On hold: ${HOLD_LABEL[o.hold]}.</b> ${esc(o.hold_note || '')}
          ${o.hold === 'address' ? `<br>The registered office is not where the shop takes deliveries. <a href="#" data-open="store:${s.id}">Confirm the delivery address</a>, then release the hold.` : ''}</div>` : ''}
        ${o.stuck ? '<div class="banner bad"><b>Stuck at the 3PL.</b> Sent more than two days ago and not picked yet. The agent raises it in the morning report.</div>' : ''}
        <div class="d-actions">
          ${n ? `<button class="btn pri" data-cmd="${esc(n.cmd)}">${n.label}</button>` : ''}
          ${!done && !o.hold ? `<button class="btn" data-toggle="hold-form">Put on hold</button>` : ''}
          ${o.hold && !(n && n.label === 'Release hold') ? `<button class="btn" data-cmd="ops orders unhold ${ref}">Release hold</button>` : ''}
          <button class="btn" data-toggle="note-form">Add note</button>
          <button class="btn" data-ask="What's the status of ${esc(ref)}?">Ask the agent</button>
        </div>
        <form class="inline-form" id="hold-form" hidden><select name="type">${Object.entries(HOLD_LABEL).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select>
          <input name="note" placeholder="Why, in a few words" required><button class="btn pri">Hold</button></form>
        <form class="inline-form" id="note-form" hidden><input name="note" placeholder="Note for the team" required><button class="btn pri">Save note</button></form>

        <section><h4>Shop</h4><div class="kv">
          <div><a href="#" data-open="store:${s.id}"><b>${esc(s.name)}</b></a> <span class="muted">${esc(PAY_LABEL[s.pay_class] || '')}</span></div>
          <div>Deliver to ${esc(s.address)}, ${esc(s.suburb)}, ${esc(s.city)} ${esc(s.postcode || '')}</div>
          ${s.registered_address ? `<div class="muted">Registered office: ${esc(s.registered_address)}</div>` : ''}
        </div></section>

        <section><h4>Lines</h4><table class="rows"><thead><tr><th>SKU</th><th>Product</th><th class="num">Qty</th><th class="num">Unit</th><th class="num">Amount</th></tr></thead><tbody>
          ${r.lines.map(l => `<tr data-open="sku:${l.sku}"><td>${l.sku}</td><td>${esc(l.name.replace('Southfield ', ''))}${l.ships_as ? '<div class="sub2">ships as its parts</div>' : ''}${l.free ? ' <span class="chip">free</span>' : ''}</td>
            <td class="num">${l.qty}</td><td class="num">${l.free ? '-' : money2(l.unit)}</td><td class="num">${l.free ? '-' : money2(l.unit * l.qty)}</td></tr>`).join('')}
          </tbody><tfoot><tr><td colspan="4" class="num">Total incl GST</td><td class="num"><b>${money2(o.total)}</b></td></tr>
          ${o.invoice_status === 'authorised' ? `<tr><td colspan="4" class="num">Paid${o.paid_on ? ' ' + short(o.paid_on) : ''}</td><td class="num">${money2(o.paid)}</td></tr>
          <tr><td colspan="4" class="num">Owed, due ${short(o.due)}</td><td class="num">${owed > 0.005 ? (o.due < data.today ? `<span class="status bad">${money2(owed)}</span>` : money2(owed)) : '-'}</td></tr>` : ''}</tfoot></table></section>

        ${o.consignment ? `<section><h4>3PL</h4><div class="kv"><div>Consignment <code>${esc(o.consignment)}</code>${o.tracking ? ` &middot; tracking <code>${esc(o.tracking)}</code>` : ''}</div>
          ${o.shipped ? `<div>Shipped ${short(o.shipped)}</div>` : ''}${o.delivered ? `<div>Delivered ${short(o.delivered)}</div>` : ''}</div></section>` : ''}

        <section><h4>History</h4><ul class="timeline">
          ${r.events.map(e => { const t = (e.tier === 'approve' || e.tier === 'block') ? e.outcome : e.tier; return `<li><span class="when">${short(e.at)} ${esc(e.at.slice(11, 16))}</span>
            ${tierBadge(t)} <code>${esc(e.command)}</code><div class="sub2">${e.actor === 'person' ? 'by ' : 'agent, asked by '}${esc(e.by_who || '-')}${e.wait_seconds ? ` &middot; waited ${Math.round(e.wait_seconds / 60)} min for a yes` : ''}</div></li>`; }).join('') || '<li class="muted">No commands recorded.</li>'}
          ${r.movements.map(m => `<li><span class="when">${short(m.date)}</span> <span class="tier read">stock</span> ${esc(m.type)} ${m.sku} ${m.qty > 0 ? '+' : ''}${m.qty} at ${esc(m.warehouse)}</li>`).join('')}
        </ul></section>

        ${!done && !['shipped', 'partially_shipped'].includes(o.state) ? `<section class="danger-zone"><h4>Cancel this order</h4>
          <form class="inline-form" id="cancel-form"><input name="reason" placeholder="Reason" required><button class="btn danger">Cancel order</button></form>
          <div class="sub2">Cancelling needs an approval, like anything that changes money.</div></section>` : ''}
      </div>`;
    return { html, bind: d => {
      formTo(d, '#hold-form', f => `ops orders hold ${ref} --type ${f.type.value} --note ${q1(f.note.value)}`);
      formTo(d, '#note-form', f => `ops orders note ${ref} ${q1(f.note.value)}`);
      formTo(d, '#cancel-form', f => `ops orders cancel ${ref} --reason ${q1(f.reason.value)}`);
    } };
  }

  async function storeDrawer(id) {
    const r = await api('/api/store/' + encodeURIComponent(id));
    if (r.error) return notFound(r);
    const s = r.store, os = r.orders.filter(o => o.state !== 'cancelled');
    const auth = os.filter(o => o.invoice_status === 'authorised');
    const owed = auth.reduce((a, o) => a + Math.max(0, o.total - o.paid), 0);
    const overdue = auth.filter(o => o.due < data.today).reduce((a, o) => a + Math.max(0, o.total - o.paid), 0);
    const life = os.reduce((a, o) => a + o.total, 0);
    const months = data.revenue.map(m => ({ month: m.month, v: os.filter(o => o.created.startsWith(m.month)).reduce((a, o) => a + o.total, 0) }));
    const mx = Math.max(1, ...months.map(m => m.v));
    const reps = [...new Set(data.stores.map(x => x.rep).filter(Boolean))].sort();
    const field = (name, label, val, type = 'text') => `<label><span>${label}</span><input name="${name}" type="${type}" value="${esc(val || '')}"></label>`;
    const select = (name, label, val, opts) => `<label><span>${label}</span><select name="${name}">${opts.map(([v, l]) => `<option value="${v}"${v === (val || '') ? ' selected' : ''}>${l}</option>`).join('')}</select></label>`;
    const prices = Object.entries(r.agreed_price || {});
    const html = dhead(esc(s.name), `${esc(s.id)} &middot; ${esc(s.suburb)}, ${esc(s.city)} &middot; ${esc(REGION_LABEL[s.region] || '')}`, stageChip(s.stage)) + `
      <div class="d-body">
        <div class="mini-kpis"><div><span>Lifetime</span><b>${money(life)}</b></div><div><span>Owed</span><b>${money(owed)}</b></div>
          <div><span>Overdue</span><b class="${overdue > 0.005 ? 'bad-text' : ''}">${money(overdue)}</b></div><div><span>Orders</span><b>${os.length}</b></div></div>
        <div class="d-actions">
          <button class="btn pri" data-ask="Order for ${esc(s.name)}: ">Start an order with the agent</button>
          ${owed > 0.005 ? `<button class="btn" data-ask="What does ${esc(s.name)} owe us?">Ask what they owe</button>` : ''}
          <a class="btn" href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(s.suburb + ', ' + s.city + ', New Zealand')}" target="_blank" rel="noopener">Suburb on Google Maps</a>
        </div>
        ${s.registered_address ? `<div class="banner warn"><b>Delivery address not confirmed.</b> The registered office (${esc(s.registered_address)}) is not the shop, so new orders hold until a person confirms where to deliver. Check the delivery address below and save to confirm it.</div>` : ''}
        <section><h4>Spend by month</h4><div class="spark">${months.map(m => `<div data-tip="<b>${m.month}</b><br>${money(m.v)}"><i style="height:${Math.max(m.v ? 4 : 0, m.v / mx * 100)}%"></i><span>${new Date(m.month + '-01T00:00:00').toLocaleString(LOC(), { month: 'short' })}</span></div>`).join('')}</div></section>
        <section><h4>Details</h4><form class="edit" id="store-form">
          ${field('owner', 'Owner', s.owner)}${field('phone', 'Phone', s.phone)}${field('email', 'Email', s.email, 'email')}
          ${field('address', 'Delivery address', s.address)}
          ${select('rep', 'Rep', s.rep, [['', 'None'], ...reps.map(x => [x, x])])}
          ${select('grade', 'Grade', s.grade, [['', 'Ungraded'], ['A', 'A'], ['B', 'B'], ['C', 'C'], ['D', 'D']])}
          ${select('stage', 'Stage', s.stage, STAGES.map(x => [x, x]))}
          <div class="form-foot"><span class="sub2">Pays: ${esc(PAY_LABEL[s.pay_class] || 'not a customer yet')}</span><button class="btn pri" ${s.registered_address ? '' : 'disabled'}>${s.registered_address ? 'Confirm and save' : 'Save changes'}</button></div>
        </form></section>
        ${prices.length ? `<section><h4>Agreed prices</h4><div class="sub2">The agent checks these before drafting, so an invoice never goes out at list price by mistake.</div>
          <table>${prices.map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${money2(v)}</td></tr>`).join('')}</table></section>` : ''}
        <section><h4>Orders</h4>${r.orders.length ? `<table class="rows"><thead><tr><th>Date</th><th>Invoice</th><th>Stage</th><th class="num">Total</th><th class="num">Owed</th></tr></thead><tbody>
          ${r.orders.map(o => `<tr data-open="order:${o.id}"><td class="nowrap">${short(o.created)}</td><td>${esc(o.invoice || o.id)}</td><td>${stateChip(o)}${o.hold ? ' <span class="status warn">hold</span>' : ''}</td>
            <td class="num">${money2(o.total)}</td><td class="num">${o.invoice_status === 'authorised' && o.total - o.paid > 0.005 ? money2(o.total - o.paid) : '-'}</td></tr>`).join('')}</tbody></table>` : '<div class="muted">No orders yet.</div>'}</section>
      </div>`;
    return { html, bind: d => {
      const f = $('#store-form', d), btn = $('button', f), confirmAddr = !!s.registered_address;
      const dirty = () => { btn.disabled = false; };
      f.addEventListener('input', dirty); f.addEventListener('change', dirty);
      f.addEventListener('submit', async e => {
        e.preventDefault(); btn.disabled = true; btn.textContent = 'Saving...';
        const body = Object.fromEntries(new FormData(f));
        if (confirmAddr) body.confirm_address = true;
        const res = await api('/api/store/' + encodeURIComponent(id), body);
        if (res.error) { toast(esc(res.error), 'bad'); btn.disabled = false; btn.textContent = 'Save changes'; return; }
        toast(res.changed.length ? `Saved ${esc(s.name)}: ${res.changed.join(', ')}.` : 'Nothing changed.');
        await load();
      });
    } };
  }

  async function skuDrawer(sku) {
    const r = await api('/api/sku/' + encodeURIComponent(sku));
    if (r.error) return notFound(r);
    const p = r.product, row = data.stock.find(s => s.sku === p.sku);
    const html = dhead(esc(p.sku) + ' &middot; ' + esc(p.name.replace('Southfield ', '')), `${esc(p.line)} &middot; list ${money2(p.price)}${p.barcode ? ' &middot; ' + esc(p.barcode) : ''}`, row ? stockStatus(row.status) : '') + `
      <div class="d-body">
        ${row ? `<div class="mini-kpis">${Object.entries(row.warehouses).map(([w, v]) => `<div><span>${w}</span><b>${v.on_hand}</b><span>${v.sold30} sold in 30d &middot; ${v.cover_days == null ? 'no recent sales' : v.cover_days + ' days cover'}</span></div>`).join('')}</div>` : ''}
        ${p.ships_as ? `<div class="banner">A bundle: invoiced as one line, shipped as its parts, so the 3PL picks real SKUs. Parts: ${esc(JSON.parse(p.ships_as).map(x => x[0] + ' x' + x[1]).join(', '))}</div>` : ''}
        ${row ? `<section><h4>On hand, last 120 days</h4>${stockLines(r.series)}</section>` : ''}
        ${row ? `<section><h4>Record a count</h4><div class="sub2">A stocktake difference goes in as a movement with a reason. It needs an approval, because it changes what the business owns.</div>
          <form class="inline-form" id="adjust-form"><select name="wh"><option>Auckland</option><option>Christchurch</option></select>
          <input name="qty" type="number" step="1" placeholder="+/- qty" required style="width:90px"><input name="reason" placeholder="Reason" required><button class="btn pri">Adjust</button></form></section>` : ''}
        ${r.buyers.length ? `<section><h4>Top buyers</h4><table class="rows"><tbody>${r.buyers.map(b => `<tr data-open="store:${b.store_id}"><td>${esc(b.customer)}</td><td class="num">${b.qty}</td><td class="muted nowrap">last ${short(b.last)}</td></tr>`).join('')}</tbody></table></section>` : ''}
        <section><h4>Ledger</h4><table class="rows"><thead><tr><th>Date</th><th>Warehouse</th><th>Type</th><th class="num">Qty</th><th>Ref</th></tr></thead><tbody>
          ${r.movements.map(m => `<tr ${/^INV-/.test(m.ref || '') ? `data-open="order:${m.ref}"` : 'class="nolink"'}><td class="nowrap">${short(m.date)}</td><td>${esc(m.warehouse)}</td><td>${esc(m.type)}</td>
            <td class="num ${m.qty < 0 ? 'neg' : 'pos'}">${m.qty > 0 ? '+' : ''}${m.qty}</td><td class="sub2">${esc(m.ref || '')}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">No movements.</td></tr>'}</tbody></table></section>
      </div>`;
    return { html, bind: d => {
      if (row) bindLines(d, r.series);
      formTo(d, '#adjust-form', f => `ops stock adjust ${p.sku} ${f.wh.value} ${parseInt(f.qty.value, 10)} --reason ${q1(f.reason.value)}`);
    } };
  }

  function formTo(root, sel, build) {
    const f = $(sel, root); if (!f) return;
    f.addEventListener('submit', e => { e.preventDefault(); runCommand(build(f)); });
  }

  /* ================================================================ actions through the gate */
  async function runCommand(command, confirmed) {
    const res = await api('/api/run', { command, confirmed: !!confirmed });
    if (res.needs_confirm) return confirmModal(command, res.summary);
    if (res.tier === 'block') { toast(`${tierBadge('blocked')} ${esc(res.output)}`, 'bad'); await load(); return; }
    if (!res.ok) { toast(`<b>Not done.</b> ${esc(res.output)}`, 'bad'); return; }
    toast(`${tierBadge(res.tier === 'approve' ? 'approved' : res.tier)} ${esc(res.output).replace(/\n/g, '<br>')}`);
    qLastActor = 'you';
    await load();
  }
  function confirmModal(command, summary) {
    const m = document.createElement('div');
    m.className = 'modal-wrap';
    m.innerHTML = `<div class="modal" role="alertdialog" aria-modal="true" aria-label="Approval needed"><h3>This needs a yes</h3>
      <div class="sub2">It moves goods or money, so the gate asks every time - the same card the team gets in chat.</div>
      <pre>${esc(summary)}</pre><div class="sub2">Runs exactly: <code>${esc(command)}</code></div>
      <div class="btns"><button class="btn allow">Allow once</button><button class="btn deny">Cancel</button></div></div>`;
    $('.viz-root').appendChild(m);
    const close = () => m.remove();
    $('.deny', m).onclick = close;
    m.addEventListener('click', e => { if (e.target === m) close(); });
    $('.allow', m).onclick = () => { close(); runCommand(command, true); };
    $('.allow', m).focus();
  }

  /* ================================================================ chat */
  const logEl = $('#log');
  const linkify = s => esc(s).replace(/\b(INV-\d{3,5}B?|O\d{4}-\d{2})\b/g, '<a href="#" data-open="order:$1">$1</a>');
  // Models answer in Markdown. A small renderer for what they use in chat: paragraphs, bold, code,
  // lists and tables. The text is escaped first, so nothing the model writes becomes markup of its own.
  const ITEM = /^\s*([-*•]|\d+[.)])\s+/, ROW = /^\s*\|.*\|\s*$/, HEAD = /^#{1,4}\s+/;
  const inline = s => s.replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/\b(INV-\d{3,5}B?|O\d{4}-\d{2})\b/g, '<a href="#" data-open="order:$1">$1</a>');
  function md(text) {
    const lines = esc(text).split('\n'), out = [];
    const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => inline(c.trim()));
    for (let i = 0; i < lines.length;) {
      const l = lines[i];
      if (ROW.test(l)) {
        const rows = [];
        while (i < lines.length && ROW.test(lines[i])) rows.push(lines[i++]);
        const [head, ...body] = rows.filter(r => !/^\s*\|[\s:|-]+\|\s*$/.test(r));
        out.push('<table class="md-t"><thead><tr>' + cells(head).map(c => `<th>${c}</th>`).join('') + '</tr></thead><tbody>'
          + body.map(r => '<tr>' + cells(r).map(c => `<td>${c}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
      } else if (ITEM.test(l)) {
        const tag = /^\s*\d/.test(l) ? 'ol' : 'ul', items = [];
        while (i < lines.length && ITEM.test(lines[i])) items.push(lines[i++].replace(ITEM, ''));
        out.push(`<${tag}>` + items.map(x => `<li>${inline(x)}</li>`).join('') + `</${tag}>`);
      } else if (HEAD.test(l)) {
        out.push(`<p><b>${inline(l.replace(HEAD, ''))}</b></p>`); i++;
      } else if (!l.trim()) {
        i++;
      } else {
        const para = [];
        while (i < lines.length && lines[i].trim() && !ROW.test(lines[i]) && !ITEM.test(lines[i]) && !HEAD.test(lines[i])) para.push(lines[i++]);
        out.push(`<p>${inline(para.join('<br>'))}</p>`);
      }
    }
    return out.join('');
  }
  function add(html, cls) {
    const d = document.createElement('div');
    d.className = cls; d.innerHTML = html;
    logEl.appendChild(d); logEl.scrollTop = logEl.scrollHeight;
    return d;
  }
  function toolEvent(e) {
    const t = e.outcome === 'ran' ? e.tier : e.outcome;
    add(`<details><summary>${tierBadge(t)}<code>${esc(e.command)}</code></summary><pre>${linkify(e.output || '(no output)')}</pre></details>`, 'tool');
  }
  function approvalCard(p) {
    const card = add(`<div class="why">Needs your approval - this moves goods or money. You are the approver.</div>
      <pre>${linkify(p.summary || p.command)}</pre><div class="muted" style="font-size:11.5px">Runs exactly: <code>${esc(p.command)}</code></div>
      <div class="btns"><button class="btn allow">Allow once</button><button class="btn deny">Deny</button></div>`, 'approval');
    openChat();
    $('.allow', card).onclick = () => decide(card, true);
    $('.deny', card).onclick = () => decide(card, false);
    setBusy(true, true);
  }
  async function decide(card, allow) {
    card.classList.add('done');
    $('.btns', card).innerHTML = tierBadge(allow ? 'approved' : 'denied');
    await post('/api/approval', { allow });
  }
  function show(events) {
    for (const e of events) {
      if (e.type === 'text') add(md(e.text), 'msg bot md');
      else if (e.type === 'tool') toolEvent(e);
      else if (e.type === 'approval') approvalCard(e);
      else if (e.type === 'error') add(esc(e.text), 'msg err');
    }
  }
  let busy = false;
  function setBusy(b, waitingCard) {
    busy = b;
    $('#send').disabled = b; $('#input').disabled = b;
    $('#input').placeholder = waitingCard ? 'Answer the approval card first' : 'Message the agent... (Enter to send)';
    $('#fab-badge').hidden = !waitingCard;
  }
  async function post(url, body) {
    setBusy(true);
    qLastActor = 'agent';
    const typing = add('<span class="dots"><i></i><i></i><i></i></span>', 'typing');
    try {
      const res = await api(url, body);
      typing.remove();
      show(res.events || []);
      if (!res.pending) setBusy(false);
    } catch (err) {
      typing.remove(); add('Could not reach the server.', 'msg err'); setBusy(false);
    }
    await load();
    if (!busy) $('#input').focus();
  }
  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    $('#examples')?.remove();
    add(esc(text), 'msg user');
    $('#input').value = '';
    await post('/api/chat', { text, lang: document.documentElement.lang === 'zh-CN' ? 'zh' : 'en' });
  }
  const app = $('.app');
  const chatOpen = () => app.classList.contains('chat-open');
  function openChat() {
    app.classList.add('chat-open'); try { localStorage.setItem('sf-chat', '1'); } catch (e) { /* private mode */ }
    if (!$('#input').disabled) $('#input').focus();
    logEl.scrollTop = logEl.scrollHeight;
  }
  function closeChat() { app.classList.remove('chat-open'); try { localStorage.setItem('sf-chat', '0'); } catch (e) { /* private mode */ } $('#agent-fab').focus(); }
  function ask(text) {
    openChat();
    const i = $('#input');
    if (i.disabled) { toast('Answer the approval card in the chat first.', 'bad'); return; }
    i.value = text; i.focus(); i.setSelectionRange(text.length, text.length);
    $('.chat').classList.remove('pulse'); void $('.chat').offsetWidth; $('.chat').classList.add('pulse');
  }

  /* ================================================================ wiring */
  function go(v, set) {
    if (set && F[v]) Object.assign(F[v], set);
    view = v;
    if (location.hash !== '#/' + v) history.replaceState(null, '', '#/' + v);
    render();
    $('.board').scrollTop = 0;
  }
  const lowerFirst = ['name', 'customer', 'sku', 'cover_days', 'oldest_due', 'suburb', 'invoice', 'due', 'rep', 'stage', 'grade', 'state'];

  document.addEventListener('click', e => {
    const t = e.target;
    if (!t.closest) return;
    const cmd = t.closest('[data-cmd]');
    if (cmd) { e.preventDefault(); e.stopPropagation(); runCommand(cmd.dataset.cmd); return; }
    const askB = t.closest('[data-ask]');
    if (askB) { e.preventDefault(); e.stopPropagation(); ask(askB.dataset.ask); return; }
    const tog = t.closest('[data-toggle]');
    if (tog) { const f = $('#' + tog.dataset.toggle); f.hidden = !f.hidden; if (!f.hidden) $('input', f).focus(); return; }
    if (t.closest('[data-close]')) { closeDrawer(); return; }
    if (t.closest('[data-qall]')) { qAll = !qAll; render(); return; }
    const f = t.closest('[data-f]');
    if (f) { const [v, k] = f.dataset.f.split('.'); F[v][k] = f.dataset.v; render(); return; }
    const so = t.closest('[data-sort]');
    if (so) { const [v, k] = so.dataset.sort.split('.'); S[v] = [k, S[v][0] === k ? -S[v][1] : (lowerFirst.includes(k) ? 1 : -1)]; render(); return; }
    const g = t.closest('[data-go]');
    if (g) { tip.hidden = true; go(g.dataset.go, JSON.parse(g.dataset.set || '{}')); return; }
    const o = t.closest('[data-open]');
    if (o) { e.preventDefault(); const [k, ...rest] = o.dataset.open.split(':'); openDrawer(k, rest.join(':')); }
  });
  document.addEventListener('input', e => {
    if (e.target.id === 'q') { F[e.target.dataset.q].q = e.target.value; render(); }
  });
  document.addEventListener('keydown', e => {
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if (e.key === 'Escape') {
      if ($('.modal-wrap')) $('.modal-wrap').remove(); else if (chatOpen()) closeChat(); else if (drawer) closeDrawer(); else if (typing) document.activeElement.blur();
      return;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '/' && $('#q')) { e.preventDefault(); $('#q').focus(); }
    const n = parseInt(e.key, 10);
    if (n >= 1 && n <= VIEWS.length) go(VIEWS[n - 1]);
  });

  $('#agent-fab').addEventListener('click', openChat);
  $('#chat-close').addEventListener('click', closeChat);
  try { if (localStorage.getItem('sf-chat') === '1') app.classList.add('chat-open'); } catch (e) { /* private mode */ }
  $('#chat-form').addEventListener('submit', e => { e.preventDefault(); send($('#input').value); });
  $('#input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send($('#input').value); } });
  // The example prompts send what they show: the scripted agent reads English and Chinese.
  $('#examples').addEventListener('click', e => { if (e.target.tagName === 'BUTTON') send(e.target.textContent); });
  window.addEventListener('sf-lang', () => { if (!data) return; header(); render(); if (drawer) openDrawer(drawer.kind, drawer.id, true); });
  $$('.side button[data-view]').forEach(b => b.addEventListener('click', () => go(b.dataset.view)));
  $('#reset').addEventListener('click', async () => { await api('/api/reset', {}); location.hash = ''; location.reload(); });
  window.addEventListener('hashchange', () => { const v = location.hash.slice(2); if (VIEWS.includes(v) && v !== view) go(v); });

  const start = location.hash.slice(2);
  if (VIEWS.includes(start)) view = start;
  load();
})();
