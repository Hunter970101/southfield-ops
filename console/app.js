/* Southfield Ops console: dashboard views + the agent chat. No framework, no build step. */
(function () {
  'use strict';

  const $ = (s, el = document) => el.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = v => '$' + Number(v || 0).toLocaleString('en-NZ', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
  const money2 = v => '$' + Number(v || 0).toLocaleString('en-NZ', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const css = name => getComputedStyle($('.viz-root')).getPropertyValue(name).trim();

  const STATE_LABEL = { received: 'Received', invoiced: 'Invoiced', at_3pl: 'At 3PL', partially_shipped: 'Part shipped', shipped: 'Shipped' };
  const HOLD_LABEL = { address: 'No confirmed address', manual: 'Someone said wait', stock: 'Waiting for stock', pickup: 'Pickup arranged' };
  const PAY_LABEL = { prepaid: 'Prepays', occasional_late: 'Sometimes late', chronic_late: 'Usually late', consignment: 'Consignment' };

  let data = null;
  let view = 'overview';
  let changed = new Set();   // order ids the last chat turn touched, to flash
  let map = null;

  /* ------------------------------------------------------------ data */
  async function load() {
    const prev = data;
    const r = await fetch('/api/state', { credentials: 'same-origin' });
    data = await r.json();
    if (prev) {
      const before = new Map(prev.open_orders.map(o => [o.id, o.state + o.invoice_status + o.hold]));
      changed = new Set(data.open_orders.filter(o => before.get(o.id) !== o.state + o.invoice_status + o.hold).map(o => o.id));
    }
    header();
    render();
    if (data.session.pending && !$('.approval')) approvalCard(data.session.pending);
  }

  function header() {
    const b = data.session.brain;
    $('#brain').textContent = b === 'claude' ? 'Brain: Claude' : 'Brain: scripted demo (no model)';
    $('#brain').title = b === 'claude'
      ? 'Answers come from the Claude API.'
      : 'No model key configured, or the demo budget is used up: a small scripted stand-in drives the same tools and approval gate.';
    $('#turns').textContent = data.session.turns_left + ' messages left';
  }

  /* ------------------------------------------------------------ tooltip */
  const tip = $('#tip');
  function showTip(e, html) {
    tip.innerHTML = html; tip.hidden = false;
    const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + 'px'; tip.style.top = (e.clientY + 14) + 'px';
  }
  function hideTip() { tip.hidden = true; }
  function bindTips(root) {
    root.querySelectorAll('[data-tip]').forEach(el => {
      el.addEventListener('mousemove', e => showTip(e, el.dataset.tip));
      el.addEventListener('mouseleave', hideTip);
    });
  }

  /* ------------------------------------------------------------ charts */
  // One series of vertical bars: invoiced value per month. Single series, so no legend: the title names it.
  function monthBars(rows) {
    const W = 560, H = 210, L = 46, B = 24, T = 14;
    const max = Math.max(...rows.map(r => r.invoiced), 1);
    const step = niceStep(max);
    const top = Math.ceil(max / step) * step;
    const bw = (W - L - 8) / rows.length;
    const y = v => T + (H - T - B) * (1 - v / top);
    let g = '';
    for (let v = 0; v <= top; v += step) {
      g += `<line class="gridline" x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v >= 1000 ? (v / 1000) + 'k' : v}</text>`;
    }
    const last = rows.length - 1;
    rows.forEach((r, i) => {
      const x = L + i * bw + 4, w = bw - 8, h = y(0) - y(r.invoiced);
      const m = new Date(r.month + '-01T00:00:00');
      const label = m.toLocaleString('en-NZ', { month: 'short' });
      const partial = i === last ? ' (month to date)' : '';
      g += `<path d="${roundTop(x, y(r.invoiced), w, h, 4)}" fill="var(--series-1)" data-tip="<b>${label} ${m.getFullYear()}${partial}</b><br>Invoiced ${money(r.invoiced)}<br>Paid so far ${money(r.paid)}<br>${r.orders} invoices"/>`;
      g += `<rect x="${x}" y="${T}" width="${w}" height="${H - T - B}" fill="transparent" data-tip="<b>${label} ${m.getFullYear()}${partial}</b><br>Invoiced ${money(r.invoiced)}<br>Paid so far ${money(r.paid)}<br>${r.orders} invoices"/>`;
      g += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${label}</text>`;
      if (i === last || i === last - 1) g += `<text class="val" x="${x + w / 2}" y="${y(r.invoiced) - 5}" text-anchor="middle">${money(r.invoiced)}</text>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Invoiced value by month">${g}</svg>`;
  }

  // Horizontal bars for an ordered set (pipeline stages, ageing buckets): one hue, darker as it goes on.
  function ordinalBars(items, fmt) {
    const max = Math.max(...items.map(i => i.value), 1);
    const ramp = ['--ramp-250', '--ramp-350', '--ramp-450', '--ramp-550', '--ramp-650'];
    return `<div class="obars">` + items.map((it, i) => {
      const pct = Math.max(it.value / max * 100, it.value ? 2 : 0);
      return `<div class="obar" data-tip="<b>${esc(it.label)}</b><br>${esc(fmt(it.value))}${it.note ? '<br>' + esc(it.note) : ''}"
        style="display:grid;grid-template-columns:110px 1fr 70px;align-items:center;gap:8px;margin:5px 0;font-size:12.5px">
        <span>${esc(it.label)}</span>
        <span style="background:var(--surface-2);border-radius:4px;height:14px;position:relative">
          <span style="position:absolute;left:0;top:0;bottom:0;width:${pct}%;background:var(${ramp[Math.round(i * (ramp.length - 1) / Math.max(items.length - 1, 1))]});border-radius:0 4px 4px 0"></span>
        </span>
        <span style="text-align:right;font-variant-numeric:tabular-nums">${esc(fmt(it.value))}</span></div>`;
    }).join('') + `</div>`;
  }

  function niceStep(max) {
    const raw = max / 4, p = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw);
  }
  function roundTop(x, y, w, h, r) {
    r = Math.min(r, w / 2, h);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  }

  function stockStatus(s) {
    if (s === 'out') return '<span class="status bad">Out</span>';
    if (s === 'urgent') return '<span class="status bad">Under a week</span>';
    if (s === 'low') return '<span class="status serious">Under two weeks</span>';
    return '<span class="status good">OK</span>';
  }

  /* ------------------------------------------------------------ views */
  const views = {
    overview() {
      const k = data.kpis, a = data.agent.last30;
      const auto = (a.read || 0) + (a.free || 0), asked = (a.approved || 0) + (a.denied || 0) + (a.timed_out || 0);
      const low = data.stock.filter(s => s.status !== 'ok').sort((x, y) => (x.cover_days ?? 999) - (y.cover_days ?? 999));
      return `
      <div class="grid kpis">
        ${kpi('Open orders', k.open_orders, `${k.on_hold} on hold, ${k.stuck} stuck`)}
        ${kpi('Invoiced, last 30 days', money(k.revenue_30d), 'incl GST')}
        ${kpi('Owed to us', money(k.owed), `${money(k.overdue)} overdue`)}
        ${kpi('Lines running low', k.low_stock, 'under two weeks of cover')}
        ${kpi('Agent actions, 30 days', auto + asked, `${asked} needed a person, ${a.blocked || 0} blocked`)}
        ${kpi('Active stores', k.active_stores, 'of ' + data.stores.length + ' on the map')}
      </div>
      <div class="grid two">
        <div class="card"><h3>Invoiced by month</h3><div class="sub">Total invoice value incl GST. Hover a bar for what has been paid.</div>${monthBars(data.revenue)}</div>
        <div class="card"><h3>Open orders by stage</h3><div class="sub">Orders the team has not seen delivered yet.</div>
          ${ordinalBars(Object.entries(data.pipeline).map(([s, v]) => ({ label: STATE_LABEL[s], value: v })), v => v + ' orders')}
          <div class="sub" style="margin-top:10px">Holds are flags, not stages: ${data.open_orders.filter(o => o.hold).length} open orders carry one. See Pipeline.</div>
        </div>
        <div class="card"><h3>Restock first</h3><div class="sub">Days of cover = on hand / last 30 days' sales, per warehouse; the worse one counts.</div>
          <table><thead><tr><th>SKU</th><th>Product</th><th class="num">Cover</th><th>Status</th></tr></thead><tbody>
          ${low.slice(0, 7).map(s => `<tr><td>${s.sku}</td><td>${esc(s.name.replace('Southfield ', ''))}</td><td class="num">${s.cover_days ?? '-'}d</td><td>${stockStatus(s.status)}</td></tr>`).join('') || '<tr><td colspan="4">Nothing low.</td></tr>'}
          </tbody></table></div>
        <div class="card"><h3>What the agent did last</h3><div class="sub">Every command it ran, and who said yes.</div>${agentTable(data.agent.recent.slice(0, 8))}</div>
      </div>`;
    },

    pipeline() {
      const lanes = Object.keys(STATE_LABEL).map(st => {
        const os = data.open_orders.filter(o => o.state === st);
        return `<div class="lane"><h4><span>${STATE_LABEL[st]}</span><span>${os.length}</span></h4>${os.map(ocard).join('') || '<div class="muted" style="font-size:12px;padding:4px">-</div>'}</div>`;
      }).join('');
      return `<div class="card" style="margin-bottom:12px"><h3>Every request is one order, from the chat message to the parcel on the counter</h3>
        <div class="sub">An order's stage is worked out from the accounting system and the 3PL, never typed in. A hold is a flag on top of the stage: the work goes on around it, so nothing waits silently.</div></div>
        <div class="lanes">${lanes}</div>`;
    },

    stores() {
      const rows = data.stores.slice().sort((a, b) => b.overdue - a.overdue || b.lifetime - a.lifetime);
      return `<div class="card"><h3>The store network</h3><div class="sub">Pins sit in real suburbs; the shops, owners and figures are invented.</div>
        <div class="legend"><span><i style="background:var(--series-1)"></i>Active customer</span><span><i style="background:var(--series-2)"></i>Prospect (lead, contacted, sampled)</span><span><i style="background:var(--series-3)"></i>Lapsed</span></div>
        <div id="map"></div></div>
        <div class="card" style="margin-top:12px"><h3>Stores</h3>
        <table><thead><tr><th>Store</th><th>Suburb</th><th>Stage</th><th>Grade</th><th>Pays</th><th class="num">Lifetime</th><th class="num">Overdue</th><th>Last order</th></tr></thead><tbody>
        ${rows.map(s => `<tr><td>${esc(s.name)}</td><td>${esc(s.suburb)}</td><td>${s.stage}</td><td>${s.grade || '-'}</td><td>${PAY_LABEL[s.pay_class] || '-'}</td><td class="num">${money(s.lifetime)}</td><td class="num">${s.overdue ? money(s.overdue) : '-'}</td><td>${s.last_order || '-'}</td></tr>`).join('')}
        </tbody></table></div>`;
    },

    stock() {
      const rows = data.stock.slice().sort((x, y) => (x.cover_days ?? 999) - (y.cover_days ?? 999));
      return `<div class="card"><h3>Stock by warehouse</h3><div class="sub">On hand is always the sum of the stock ledger's movements - a number is never typed over.</div>
        <table><thead><tr><th>SKU</th><th>Product</th><th class="num">Auckland</th><th class="num">cover</th><th class="num">Christchurch</th><th class="num">cover</th><th class="num">Sold 30d</th><th>Status</th></tr></thead><tbody>
        ${rows.map(s => { const a = s.warehouses.Auckland, c = s.warehouses.Christchurch; return `<tr><td>${s.sku}</td><td>${esc(s.name.replace('Southfield ', ''))}</td><td class="num">${a.on_hand}</td><td class="num">${a.cover_days ?? '-'}${a.cover_days != null ? 'd' : ''}</td><td class="num">${c.on_hand}</td><td class="num">${c.cover_days ?? '-'}${c.cover_days != null ? 'd' : ''}</td><td class="num">${a.sold30 + c.sold30}</td><td>${stockStatus(s.status)}</td></tr>`; }).join('')}
        </tbody></table></div>`;
    },

    receivables() {
      const ag = data.aging;
      return `<div class="grid two">
        <div class="card"><h3>Owed, by how late</h3><div class="sub">Approved invoices not yet fully paid, by days past the due date (20th of the next month).</div>
          ${ordinalBars([{ label: 'Not due yet', value: ag.current }, { label: '1-30 days late', value: ag['1-30'] }, { label: '31-60 days late', value: ag['31-60'] }, { label: 'Over 60 days', value: ag['60+'] }], money)}</div>
        <div class="card"><h3>Four kinds of payer</h3><div class="sub">Chasing differs by kind: consignment is settled monthly for what sold, not chased.</div>
          ${ordinalBars(Object.entries(PAY_LABEL).map(([k, l]) => ({ label: l, value: data.receivables.filter(r => r.pay_class === k).reduce((s, r) => s + r.owed, 0) })), money)}</div>
      </div>
      <div class="card" style="margin-top:12px"><h3>Who owes what</h3>
        <table><thead><tr><th>Store</th><th>Pays</th><th class="num">Invoices</th><th class="num">Owed</th><th class="num">Overdue</th><th>Oldest due</th></tr></thead><tbody>
        ${data.receivables.map(r => `<tr><td>${esc(r.name)}</td><td>${PAY_LABEL[r.pay_class] || '-'}</td><td class="num">${r.invoices}</td><td class="num">${money2(r.owed)}</td><td class="num">${r.overdue ? '<span class="status bad">' + money2(r.overdue) + '</span>' : '-'}</td><td>${r.oldest_due}</td></tr>`).join('')}
        </tbody></table></div>`;
    },

    agent() {
      const a = data.agent.last30;
      const w = data.agent.median_wait_seconds;
      return `<div class="grid kpis">
        ${kpi('Ran without asking', (a.read || 0) + (a.free || 0), 'reads and low-risk writes')}
        ${kpi('Approved by a person', a.approved || 0, w ? 'median wait ' + Math.round(w / 60) + ' min' : '')}
        ${kpi('Denied', a.denied || 0, 'stopped and asked instead')}
        ${kpi('Blocked by the gate', a.blocked || 0, 'never ran')}
      </div>
      <div class="card"><h3>The approval gate</h3><div class="sub">Every command is classified before it runs - read, free, approve or block (ops/policy.py). Low-risk writes such as a draft invoice run at once because a person still approves the invoice; anything that moves goods or money waits for Allow, every single time.</div>
      ${agentTable(data.agent.recent)}</div>`;
    },
  };

  function kpi(label, value, note) {
    return `<div class="card kpi"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div><div class="note">${esc(note || '')}</div></div>`;
  }

  function ocard(o) {
    const flags = [];
    if (o.hold) flags.push(`<span class="status warn">${HOLD_LABEL[o.hold] || o.hold}</span>`);
    if (o.stuck) flags.push('<span class="status bad">Stuck at the 3PL</span>');
    if (o.invoice_status === 'draft') flags.push('<span class="chip">draft invoice</span>');
    const lines = o.lines.map(l => `${l.sku} x${l.qty}`).join(', ');
    return `<div class="ocard${changed.has(o.id) ? ' flash' : ''}" data-tip="${esc(o.hold_note || lines)}">
      <b>${esc(o.invoice || o.id)}</b> <span class="muted">${o.created.slice(5)}</span><br>${esc(o.customer)}<br>
      <span class="muted">${esc(o.suburb)} &middot; ${money(o.total)}</span>${flags.length ? '<div class="flag">' + flags.join(' ') + '</div>' : ''}</div>`;
  }

  function agentTable(rows) {
    if (!rows.length) return '<div class="muted">Nothing yet.</div>';
    return `<table><thead><tr><th>When</th><th>Command</th><th>Outcome</th><th>By</th></tr></thead><tbody>
      ${rows.map(e => { const t = (e.tier === 'approve' || e.tier === 'block') ? e.outcome : e.tier; return `<tr><td>${esc(e.at.replace('T', ' ').slice(5))}</td><td><code style="font-size:11.5px">${esc(e.command)}</code></td><td><span class="tier ${t === 'timed_out' ? 'denied' : t}">${esc(t.replace('_', ' '))}</span></td><td>${esc(e.by_who || '')}</td></tr>`; }).join('')}
      </tbody></table>`;
  }

  function render() {
    if (map) { map.remove(); map = null; }
    const el = $('#view');
    el.innerHTML = views[view]();
    bindTips(el);
    if (view === 'stores') drawMap();
  }

  function drawMap() {
    if (!window.maplibregl) { $('#map').innerHTML = '<div class="muted" style="padding:12px">Map library did not load.</div>'; return; }
    map = new maplibregl.Map({ container: 'map', style: 'https://tiles.openfreemap.org/styles/positron', center: [172.5, -41.0], zoom: 4.4, attributionControl: { compact: true } });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    const color = s => s.stage === 'active' ? css('--series-1') : s.stage === 'lapsed' ? css('--series-3') : css('--series-2');
    map.on('load', () => {
      map.addSource('stores', { type: 'geojson', data: { type: 'FeatureCollection', features: data.stores.filter(s => s.lat).map(s => ({
        type: 'Feature', geometry: { type: 'Point', coordinates: [s.lng, s.lat] },
        properties: { name: s.name, suburb: s.suburb, stage: s.stage, owed: s.owed, overdue: s.overdue, color: color(s), last: s.last_order || '-' } })) } });
      map.addLayer({ id: 'stores', type: 'circle', source: 'stores', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 4, 11, 8], 'circle-color': ['get', 'color'],
        'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2 } });
      map.on('mouseenter', 'stores', () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', 'stores', () => { map.getCanvas().style.cursor = ''; });
      map.on('click', 'stores', e => {
        const p = e.features[0].properties;
        new maplibregl.Popup().setLngLat(e.lngLat).setHTML(`<b>${esc(p.name)}</b><br>${esc(p.suburb)} &middot; ${esc(p.stage)}<br>Last order ${esc(p.last)}${Number(p.overdue) ? '<br>Overdue ' + money(p.overdue) : ''}`).addTo(map);
      });
    });
  }

  /* ------------------------------------------------------------ chat */
  const logEl = $('#log');
  function add(html, cls) {
    const d = document.createElement('div');
    d.className = cls; d.innerHTML = html;
    logEl.appendChild(d); logEl.scrollTop = logEl.scrollHeight;
    return d;
  }
  function toolEvent(e) {
    const t = e.outcome === 'ran' ? e.tier : e.outcome;
    const label = { read: 'read', free: 'ran, no button', approved: 'approved', denied: 'denied', blocked: 'blocked' }[t] || t;
    add(`<details><summary><span class="tier ${t}">${label}</span><code>${esc(e.command)}</code></summary><pre>${esc(e.output || '(no output)')}</pre></details>`, 'tool');
  }
  function approvalCard(p) {
    const card = add(`<div class="why">Needs your approval - this moves goods or money. You are the approver.</div>
      <pre>${esc(p.summary || p.command)}</pre><div class="muted" style="font-size:11.5px">Runs exactly: <code>${esc(p.command)}</code></div>
      <div class="btns"><button class="btn allow">Allow once</button><button class="btn deny">Deny</button></div>`, 'approval');
    card.querySelector('.allow').onclick = () => decide(card, true);
    card.querySelector('.deny').onclick = () => decide(card, false);
    setBusy(true, true);
  }
  async function decide(card, allow) {
    card.querySelectorAll('button').forEach(b => b.disabled = true);
    card.querySelector('.btns').innerHTML = `<span class="tier ${allow ? 'approved' : 'denied'}">${allow ? 'allowed' : 'denied'}</span>`;
    await post('/api/approval', { allow });
  }
  function show(events) {
    for (const e of events) {
      if (e.type === 'text') add(esc(e.text), 'msg bot');
      else if (e.type === 'tool') toolEvent(e);
      else if (e.type === 'approval') approvalCard(e);
      else if (e.type === 'error') add(esc(e.text), 'msg err');
    }
  }
  let busy = false;
  function setBusy(b, waitingCard) {
    busy = b;
    $('#send').disabled = b; $('#input').disabled = b && !waitingCard ? true : !!waitingCard;
    $('#input').placeholder = waitingCard ? 'Answer the approval card first' : 'Message the agent... (Enter to send)';
  }
  async function post(url, body) {
    setBusy(true);
    const typing = add('Working...', 'typing');
    try {
      const r = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      const res = await r.json();
      typing.remove();
      show(res.events || []);
      if (!res.pending) setBusy(false);
    } catch (err) {
      typing.remove(); add('Could not reach the server.', 'msg err'); setBusy(false);
    }
    await load();
  }
  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    $('#examples')?.remove();
    add(esc(text), 'msg user');
    $('#input').value = '';
    await post('/api/chat', { text });
  }

  $('#chat-form').addEventListener('submit', e => { e.preventDefault(); send($('#input').value); });
  $('#input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send($('#input').value); } });
  $('#examples').addEventListener('click', e => { if (e.target.tagName === 'BUTTON') send(e.target.textContent); });
  document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b));
    view = b.dataset.view; render();
  }));
  $('#reset').addEventListener('click', async () => {
    await fetch('/api/reset', { method: 'POST', credentials: 'same-origin' });
    location.reload();
  });

  load();
})();
