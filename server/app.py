"""
The web demo: the dashboard, and the agent in a chat panel beside it.

Each visitor gets a sandbox - a private copy of the demo database - keyed by
a cookie, so the agent's work shows on that visitor's dashboard only and the
demo resets itself. Cost is bounded four ways: messages per session,
messages per IP per day, model messages per day across the whole site (any
provider), and a monthly spend ceiling for the Claude API; past any of them
the visitor gets the scripted brain instead of the model. The provider's own
spending limit is the backstop: these counters live in memory and restart
with the server.

    uvicorn server.app:app --reload
"""
import json
import os
import statistics
import threading
import time
import uuid
from collections import defaultdict
from datetime import date, timedelta

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ops import agent, db, env, policy, tools

env.load()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAR = os.environ.get('SOUTHFIELD_VAR', os.path.join(ROOT, 'var'))
TEMPLATE = os.path.join(VAR, 'template.db')
SESSION_TTL = 6 * 3600
MAX_SESSIONS = 300
TURNS_PER_SESSION = int(os.environ.get('SOUTHFIELD_TURNS_PER_SESSION', 25))
TURNS_PER_IP_DAY = int(os.environ.get('SOUTHFIELD_TURNS_PER_IP_DAY', 60))
TURNS_PER_DAY = int(os.environ.get('SOUTHFIELD_TURNS_PER_DAY', 200))   # model messages, whole site
MONTHLY_USD = float(os.environ.get('SOUTHFIELD_MONTHLY_USD', 20))
PRICE = {'claude-opus-5-5': (4.0, 20.0), 'claude-sonnet-5-5': (2.0, 10.0), 'claude-haiku-5-5': (0.10, 0.50)}

app = FastAPI(title='Southfield Ops demo', docs_url=None, redoc_url=None)
_sessions = {}
_locks = defaultdict(threading.Lock)
_ip_turns = defaultdict(int)
_day_turns = defaultdict(int)
_spend_lock = threading.Lock()


# --------------------------------------------------------------- cost guard

def _spend_file():
    return os.path.join(VAR, 'spend-%s.json' % date.today().strftime('%Y-%m'))


def spent():
    try:
        with open(_spend_file()) as f:
            return json.load(f)['usd']
    except Exception:
        return 0.0


def record_spend(usage):
    model = os.environ.get('SOUTHFIELD_MODEL', 'claude-opus-5-5')
    pin, pout = PRICE.get(model, PRICE['claude-opus-5-5'])
    cached = getattr(usage, 'cache_read_input_tokens', 0) or 0
    usd = ((getattr(usage, 'input_tokens', 0) or 0) * pin + cached * pin * 0.1
           + (getattr(usage, 'output_tokens', 0) or 0) * pout) / 1e6
    with _spend_lock:
        total = spent() + usd
        with open(_spend_file(), 'w') as f:
            json.dump({'usd': round(total, 4)}, f)


def brain_for(ip):
    # The spend ceiling counts the Claude API only; with another provider the key is the
    # operator's own and their provider's limits apply. The message limits apply to every model.
    if _ip_turns[(ip, date.today())] >= TURNS_PER_IP_DAY or _day_turns[date.today()] >= TURNS_PER_DAY:
        return agent.ScriptedBrain()
    brain = agent.make_brain(spend=record_spend)
    if brain.name == 'claude' and spent() >= MONTHLY_USD:
        return agent.ScriptedBrain()
    return brain


# --------------------------------------------------------------- sandboxes

@app.on_event('startup')
def startup():
    os.makedirs(os.path.join(VAR, 'sessions'), exist_ok=True)
    db.build(TEMPLATE)
    for f in os.listdir(os.path.join(VAR, 'sessions')):
        try:
            os.remove(os.path.join(VAR, 'sessions', f))
        except OSError:
            pass


def _expire():
    now = time.time()
    old = [k for k, s in _sessions.items() if now - s.created > SESSION_TTL]
    if len(_sessions) - len(old) >= MAX_SESSIONS:
        old += sorted((k for k in _sessions if k not in old), key=lambda k: _sessions[k].created)[:50]
    for k in old:
        s = _sessions.pop(k, None)
        if s:
            try:
                os.remove(s.db_path)
            except OSError:
                pass


def session_for(request, response, fresh=False):
    sid = request.cookies.get('sf_session')
    s = _sessions.get(sid)
    if s and not fresh:
        return s
    _expire()
    ip = client_ip(request)
    s = agent.Session(os.path.join(VAR, 'sessions', uuid.uuid4().hex + '.db'), brain_for(ip))
    db.sandbox(TEMPLATE, s.db_path)
    _sessions[s.id] = s
    response.set_cookie('sf_session', s.id, max_age=SESSION_TTL, httponly=True, samesite='lax')
    return s


def client_ip(request):
    fwd = request.headers.get('x-forwarded-for', '')
    return fwd.split(',')[0].strip() if fwd else (request.client.host if request.client else '?')


# --------------------------------------------------------------- dashboard data

def state(con):
    today = date.today()
    t = today.isoformat()
    since30 = (today - timedelta(days=30)).isoformat()
    q = lambda sql, *a: con.execute(sql, a).fetchall()
    one = lambda sql, *a: con.execute(sql, a).fetchone()[0]

    open_orders = [dict(r) for r in q("select o.*, s.suburb, s.city from orders o join stores s on s.id = o.store_id "
                                      "where state not in ('delivered','cancelled') order by created desc")]
    for o in open_orders:
        o['lines'] = [dict(l) for l in q('select sku, qty, unit, free from order_lines where order_id = ?', o['id'])]

    revenue = [dict(r) for r in q(
        "select substr(created, 1, 7) month, round(sum(total), 2) invoiced, round(sum(paid), 2) paid, count(*) orders "
        "from orders where invoice is not null and state != 'cancelled' group by 1 order by 1")]

    owed_rows = [dict(r) for r in q(
        "select o.store_id, s.name, s.pay_class, s.suburb, round(sum(o.total - o.paid), 2) owed, "
        "round(sum(case when o.due < ? then o.total - o.paid else 0 end), 2) overdue, min(o.due) oldest_due, "
        "count(*) invoices from orders o join stores s on s.id = o.store_id "
        "where o.invoice_status = 'authorised' and o.state != 'cancelled' and o.total - o.paid > 0.005 "
        "group by 1 order by overdue desc, owed desc", t)]
    aging = {'current': 0.0, '1-30': 0.0, '31-60': 0.0, '60+': 0.0}
    for r in q("select due, total - paid owed from orders where invoice_status = 'authorised' and "
               "state != 'cancelled' and total - paid > 0.005"):
        late = (today - date.fromisoformat(r['due'])).days
        key = 'current' if late <= 0 else '1-30' if late <= 30 else '31-60' if late <= 60 else '60+'
        aging[key] = round(aging[key] + r['owed'], 2)

    bal = tools.on_hand(con)
    sold = {(r['sku'], r['warehouse']): -r['q'] for r in q(
        "select sku, warehouse, sum(qty) q from movements where type = 'Sale' and date >= ? group by 1, 2", since30)}
    stock = []
    for p in q("select * from products where pack != 'bundle' order by sku"):
        row = {'sku': p['sku'], 'name': p['name'], 'flavour': p['flavour'], 'line': p['line'], 'warehouses': {}}
        worst = None
        for wh in ('Auckland', 'Christchurch'):
            have, s30 = bal.get((p['sku'], wh), 0), sold.get((p['sku'], wh), 0)
            cover = round(have / (s30 / 30)) if s30 else None
            row['warehouses'][wh] = {'on_hand': have, 'sold30': s30, 'cover_days': cover}
            if cover is not None and (worst is None or cover < worst):
                worst = cover
        row['cover_days'] = worst
        row['status'] = ('out' if worst == 0 else 'urgent' if worst is not None and worst < 7 else
                         'low' if worst is not None and worst < 14 else 'ok')
        stock.append(row)

    stores = [dict(r) for r in q(
        "select s.id, s.name, s.suburb, s.city, s.region, s.lat, s.lng, s.stage, s.grade, s.pay_class, s.rep, "
        "max(o.created) last_order, coalesce(sum(case when o.state != 'cancelled' then o.total end), 0) lifetime "
        "from stores s left join orders o on o.store_id = s.id group by s.id order by s.name")]
    owed_by = {r['store_id']: r for r in owed_rows}
    for s in stores:
        s['owed'] = owed_by.get(s['id'], {}).get('owed', 0)
        s['overdue'] = owed_by.get(s['id'], {}).get('overdue', 0)

    log = [dict(r) for r in q("select * from agent_log where at >= ? order by id", since30)]
    tiers = defaultdict(int)
    for e in log:
        tiers[e['outcome'] if e['tier'] in ('approve', 'block') else e['tier']] += 1
    waits = [e['wait_seconds'] for e in log if e['tier'] == 'approve' and e['wait_seconds']]

    return {
        'today': t,
        'kpis': {
            'open_orders': len(open_orders),
            'on_hold': sum(1 for o in open_orders if o['hold']),
            'stuck': sum(1 for o in open_orders if o['stuck']),
            'revenue_30d': round(one("select coalesce(sum(total), 0) from orders where created >= ? and "
                                     "invoice is not null and state != 'cancelled'", since30), 2),
            'owed': round(sum(r['owed'] for r in owed_rows), 2),
            'overdue': round(sum(r['overdue'] for r in owed_rows), 2),
            'low_stock': sum(1 for s in stock if s['status'] != 'ok'),
            'active_stores': one("select count(*) from stores where stage = 'active'"),
        },
        'revenue': revenue,
        'orders': [dict(r) for r in q(
            "select o.id, o.invoice, o.store_id, o.customer, o.created, o.state, o.hold, o.stuck, o.invoice_status, "
            "o.total, o.paid, o.due, o.warehouse, o.method, s.suburb, s.region from orders o "
            "join stores s on s.id = o.store_id order by o.created desc, o.id desc")],
        'pipeline': {st: sum(1 for o in open_orders if o['state'] == st) for st in db.STATES[:-1]},
        'open_orders': open_orders,
        'receivables': owed_rows[:40],
        'aging': aging,
        'stock': stock,
        'stores': stores,
        'agent': {
            'last30': dict(tiers),
            'median_wait_seconds': int(statistics.median(waits)) if waits else None,
            'recent': list(reversed(log[-400:])),
        },
    }


# --------------------------------------------------------------- routes

@app.get('/api/state')
def api_state(request: Request, response: Response):
    s = session_for(request, response)
    con = db.connect(s.db_path)
    try:
        data = state(con)
    finally:
        con.close()
    data['session'] = {'brain': s.brain.name, 'brain_label': getattr(s.brain, 'label', s.brain.name), 'turns_left': max(0, TURNS_PER_SESSION - s.user_turns),
                       'pending': _pending(s)}
    return data


def _pending(s):
    if not s.pending:
        return None
    return {'command': s.pending['block']['input'].get('command', ''), 'summary': s.pending['decision'].summary}


@app.post('/api/chat')
async def api_chat(request: Request, response: Response):
    body = await request.json()
    text = str(body.get('text', '')).strip()[:2000]
    s = session_for(request, response)
    if not text:
        return JSONResponse({'events': [{'type': 'error', 'text': 'Empty message.'}]})
    if s.user_turns >= TURNS_PER_SESSION:
        return JSONResponse({'events': [{'type': 'error', 'text': 'This demo session has used its %d messages. '
                                         'Press Reset to start a new one.' % TURNS_PER_SESSION}]})
    s.lang = 'zh' if str(body.get('lang', '')).lower().startswith('zh') else 'en'
    ip = client_ip(request)
    _ip_turns[(ip, date.today())] += 1
    if s.brain.name != 'scripted':
        if (_ip_turns[(ip, date.today())] > TURNS_PER_IP_DAY or _day_turns[date.today()] >= TURNS_PER_DAY
                or (s.brain.name == 'claude' and spent() >= MONTHLY_USD)):
            s.brain = agent.ScriptedBrain()
        else:
            _day_turns[date.today()] += 1
    return _run(s, lambda con: agent.send(s, text, con))


@app.post('/api/approval')
async def api_approval(request: Request, response: Response):
    body = await request.json()
    s = session_for(request, response)
    return _run(s, lambda con: agent.resolve(s, bool(body.get('allow')), con, approver='visitor'))


def _run(s, fn):
    with _locks[s.id]:
        con = db.connect(s.db_path)
        try:
            events = fn(con)
        finally:
            con.close()
    return JSONResponse({'events': events, 'pending': _pending(s), 'brain': s.brain.name,
                         'turns_left': max(0, TURNS_PER_SESSION - s.user_turns)})


@app.post('/api/reset')
def api_reset(request: Request, response: Response):
    s = session_for(request, response, fresh=True)
    return {'ok': True, 'brain': s.brain.name}


# --------------------------------------------------------------- detail and actions

def _db(request, response):
    s = session_for(request, response)
    return s, db.connect(s.db_path)


def _events(con, o):
    keys = [o['id']] + ([o['invoice']] if o['invoice'] else [])
    where = ' or '.join(['command like ?'] * len(keys))
    rows = con.execute('select * from agent_log where order_id = ? or %s order by at, id' % where,
                       [o['id']] + ['%%%s%%' % k for k in keys]).fetchall()
    return [dict(r) for r in rows]


def _order_id(con, command):
    """The order a command is about, so the dashboard can show it in that order's history."""
    for word in command.split()[3:4]:
        r = con.execute('select id from orders where id = ? or invoice = ? or invoice = ?',
                        (word, word, 'INV-' + word)).fetchone()
        if r:
            return r['id']
    return None


@app.get('/api/order/{oid}')
def api_order(oid: str, request: Request, response: Response):
    s, con = _db(request, response)
    try:
        o = con.execute('select * from orders where id = ? or invoice = ?', (oid, oid)).fetchone()
        if not o:
            return JSONResponse({'error': 'No such order.'}, status_code=404)
        st = con.execute('select * from stores where id = ?', (o['store_id'],)).fetchone()
        lines = [dict(r) for r in con.execute(
            'select l.sku, p.name, l.qty, l.unit, l.free, p.ships_as from order_lines l '
            'join products p on p.sku = l.sku where l.order_id = ? order by l.rowid', (o['id'],))]
        moves = [dict(r) for r in con.execute('select * from movements where ref in (?, ?) order by date',
                                              (o['invoice'] or '-', o['id']))]
        return {'order': dict(o), 'store': dict(st), 'lines': lines, 'events': _events(con, o), 'movements': moves}
    finally:
        con.close()


@app.get('/api/store/{sid}')
def api_store(sid: str, request: Request, response: Response):
    s, con = _db(request, response)
    try:
        st = con.execute('select * from stores where id = ?', (sid,)).fetchone()
        if not st:
            return JSONResponse({'error': 'No such store.'}, status_code=404)
        orders = [dict(r) for r in con.execute(
            'select id, invoice, created, state, hold, invoice_status, total, paid, due from orders '
            'where store_id = ? order by created desc, id desc', (sid,))]
        return {'store': dict(st), 'orders': orders, 'agreed_price': json.loads(st['agreed_price'] or '{}')}
    finally:
        con.close()


@app.get('/api/sku/{sku}')
def api_sku(sku: str, request: Request, response: Response):
    s, con = _db(request, response)
    try:
        p = con.execute('select * from products where sku = ?', (sku.upper(),)).fetchone()
        if not p:
            return JSONResponse({'error': 'No such product.'}, status_code=404)
        moves = [dict(r) for r in con.execute('select * from movements where sku = ? order by date, id', (p['sku'],))]
        start = date.today() - timedelta(days=120)
        series = {}
        for wh in ('Auckland', 'Christchurch'):
            mine = [m for m in moves if m['warehouse'] == wh]
            bal = sum(m['qty'] for m in mine if m['date'] < start.isoformat())
            by_day = defaultdict(int)
            for m in mine:
                by_day[m['date']] += m['qty']
            out, d = [], start
            while d <= date.today():
                bal += by_day.get(d.isoformat(), 0) if d > start else 0
                out.append([d.isoformat(), bal])
                d += timedelta(days=1)
            series[wh] = out
        buyers = [dict(r) for r in con.execute(
            "select o.store_id, o.customer, sum(l.qty) qty, max(o.created) last from order_lines l "
            "join orders o on o.id = l.order_id where l.sku = ? and o.state != 'cancelled' "
            "group by o.store_id order by qty desc limit 8", (p['sku'],))]
        return {'product': dict(p), 'movements': list(reversed(moves))[:80], 'series': series, 'buyers': buyers}
    finally:
        con.close()


@app.post('/api/run')
async def api_run(request: Request, response: Response):
    """A dashboard button: the same command, through the same gate, as the agent's."""
    body = await request.json()
    command = str(body.get('command', '')).strip()[:500]
    s = session_for(request, response)
    d = policy.classify(command)
    with _locks[s.id]:
        con = db.connect(s.db_path)
        try:
            oid = _order_id(con, command)
            if d.tier == policy.BLOCK:
                tools.log(con, command, d.tier, 'blocked', 'you (dashboard)', order_id=oid, actor='person')
                con.commit()
                return {'ok': False, 'tier': d.tier, 'output': d.reason}
            if d.tier == policy.APPROVE and not body.get('confirmed'):
                return {'ok': False, 'tier': d.tier, 'needs_confirm': True,
                        'summary': agent._preview(con, command) or d.summary}
            try:
                out, ok = tools.run(con, command), True
            except tools.OpsError as e:
                con.rollback()
                out, ok = str(e), False
            if d.tier != policy.READ and ok:
                tools.log(con, command, d.tier, 'approved' if d.tier == policy.APPROVE else 'ran',
                          'you (dashboard)', order_id=oid, actor='person')
                con.commit()
            return {'ok': ok, 'tier': d.tier, 'output': out}
        finally:
            con.close()


EDITABLE = ('owner', 'phone', 'email', 'address', 'rep', 'grade', 'stage')
STAGES = ('lead', 'contacted', 'sampled', 'active', 'lapsed')


@app.post('/api/store/{sid}')
async def api_store_edit(sid: str, request: Request, response: Response):
    body = await request.json()
    s = session_for(request, response)
    with _locks[s.id]:
        con = db.connect(s.db_path)
        try:
            st = con.execute('select * from stores where id = ?', (sid,)).fetchone()
            if not st:
                return JSONResponse({'error': 'No such store.'}, status_code=404)
            changes = {k: str(v).strip()[:200] for k, v in body.items()
                       if k in EDITABLE and str(v).strip() != (st[k] or '')}
            if changes.get('stage', 'active') not in STAGES:
                return JSONResponse({'error': 'Stage is one of %s.' % ', '.join(STAGES)}, status_code=400)
            if changes.get('grade', '') not in ('', 'A', 'B', 'C', 'D'):
                return JSONResponse({'error': 'Grade is A to D, or blank.'}, status_code=400)
            if body.get('confirm_address') and st['registered_address']:
                changes.setdefault('address', st['address'])
            if not changes:
                return {'ok': True, 'changed': []}
            con.execute('update stores set %s where id = ?' % ', '.join('%s = ?' % k for k in changes),
                        list(changes.values()) + [sid])
            if 'address' in changes:
                # A person typed the delivery address: it is confirmed, so the address hold no longer applies.
                con.execute("update stores set registered_address = '' where id = ?", (sid,))
            tools.log(con, 'store edit %s %s' % (sid, ' '.join('%s="%s"' % kv for kv in changes.items())),
                      'free', 'ran', 'you (dashboard)', actor='person')
            con.commit()
            return {'ok': True, 'changed': list(changes)}
        finally:
            con.close()


@app.get('/healthz')
def healthz():
    return {'ok': True}


CONSOLE = os.path.join(ROOT, 'console')
app.mount('/static', StaticFiles(directory=CONSOLE), name='static')


@app.get('/')
def index():
    return FileResponse(os.path.join(CONSOLE, 'index.html'))
