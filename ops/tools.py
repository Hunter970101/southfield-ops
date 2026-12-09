"""
The ops commands: what the agent (or a person) runs to work an order through.

    orders   the order itself, from request to delivered
    invoice  the accounting system (a mock of the real one's verbs)
    wms      the third-party warehouse (a mock of the real 3PL)
    stock    the stock ledger
    api      the general-purpose write, for what no command covers
    auth     connection status

Every command is a single line of text, parsed here and run in-process
against one sandbox database. `ops.policy.classify` decides beforehand
whether it may run; this module assumes that has already happened and
only refuses what is wrong on the facts (no address, not enough stock).

    python -m ops --db var/demo.db orders report
"""
import json
import re
import shlex
from datetime import date, datetime, timedelta

from . import db as dbm

LIST_PRICE = {'can24': 31.0, 'six4': 33.0, 'chips12': 26.0, 'bundle': 85.0, 'chiller': 0.0}
STATE_LABEL = {'received': 'received', 'invoiced': 'invoiced', 'at_3pl': 'at 3PL', 'partially_shipped': 'part shipped',
               'shipped': 'shipped', 'delivered': 'delivered', 'cancelled': 'cancelled'}
HOLD_LABEL = {'address': 'no confirmed delivery address', 'manual': 'someone said wait', 'stock': 'waiting for stock',
              'pickup': 'pickup being arranged'}
METHODS = {'courier', 'pickup', 'van', '3pl_south'}


class OpsError(Exception):
    """A command that cannot do what it was asked, for a reason worth telling the agent."""


def today():
    return date.today().isoformat()


def money(x):
    return '$%s' % format(round(x or 0, 2), ',.2f')


# ------------------------------------------------------------------ parsing

def parse(argv):
    """Split argv into positionals, --options and SKU=qty pairs."""
    pos, opts, pairs = [], {}, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith('--'):
            key = a[2:]
            if i + 1 < len(argv) and not argv[i + 1].startswith('--') and key not in ('all', 'dry', 'low', 'hold'):
                opts.setdefault(key, []).append(argv[i + 1])
                i += 2
                continue
            opts[key] = [True]
        elif re.fullmatch(r'[A-Za-z]{2,4}\d{2,3}=\d+', a):
            sku, q = a.split('=')
            pairs.append((sku.upper(), int(q)))
        else:
            pos.append(a)
        i += 1
    return pos, opts, pairs


def opt(opts, name, default=None):
    v = opts.get(name)
    return v[0] if v else default


# ------------------------------------------------------------------ lookups

def store(con, q):
    """A store by id, exact name, or the one name that contains q."""
    q = (q or '').strip()
    if not q:
        raise OpsError('Which store? Give its id (ST012) or part of its name.')
    row = con.execute('select * from stores where id = ? collate nocase', (q,)).fetchone()
    if row:
        return row
    rows = con.execute('select * from stores where name like ? order by name', ('%' + q + '%',)).fetchall()
    exact = [r for r in rows if r['name'].lower() == q.lower()]
    if exact:
        return exact[0]
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise OpsError('No store matches "%s". Try `ops invoice match <part of name>`.' % q)
    raise OpsError('"%s" matches %d stores: %s. Use the id.' % (
        q, len(rows), '; '.join('%s %s (%s)' % (r['id'], r['name'], r['suburb']) for r in rows[:8])))


def order(con, q):
    q = (q or '').strip()
    if re.fullmatch(r'\d{4}', q):
        q = 'INV-' + q
    row = con.execute('select * from orders where id = ? or invoice = ? collate nocase', (q, q.upper())).fetchone()
    if row:
        return row
    rows = con.execute("select * from orders where customer like ? and state not in ('delivered','cancelled') "
                       "order by created desc", ('%' + q + '%',)).fetchall()
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise OpsError('No open order matches "%s".' % q)
    raise OpsError('"%s" matches %d open orders: %s.' % (q, len(rows), ', '.join(label(r) for r in rows[:8])))


def product(con, sku):
    row = con.execute('select * from products where sku = ?', (sku.upper(),)).fetchone()
    if not row:
        raise OpsError('No SKU %s. `ops invoice items` lists them.' % sku)
    return row


def label(o):
    return '%s %s (%s)' % (o['invoice'] or 'no invoice yet', o['customer'], o['id'])


def lines(con, oid):
    return con.execute('select l.*, p.name, p.pack, p.ships_as from order_lines l join products p using (sku) '
                       'where order_id = ? order by l.rowid', (oid,)).fetchall()


def unit_price(con, s, sku):
    p = product(con, sku)
    agreed = json.loads(s['agreed_price'] or '{}')
    return agreed.get(p['pack'], p['price'])


def on_hand(con, sku=None, warehouse=None):
    q = 'select sku, warehouse, sum(qty) q from movements'
    where, args = [], []
    if sku:
        where.append('sku = ?')
        args.append(sku)
    if warehouse:
        where.append('warehouse = ?')
        args.append(warehouse)
    if where:
        q += ' where ' + ' and '.join(where)
    return {(r['sku'], r['warehouse']): r['q'] for r in con.execute(q + ' group by 1, 2', args)}


def parts(con, sku, qty):
    """What a line ships as: a bundle is its parts."""
    p = product(con, sku)
    if p['ships_as']:
        return [(s, k * qty) for s, k in json.loads(p['ships_as'])]
    return [(sku, qty)]


def totals(con, oid):
    sub = round(sum(l['qty'] * l['unit'] for l in lines(con, oid)), 2)
    con.execute('update orders set subtotal = ?, gst = ?, total = ? where id = ?',
                (sub, round(sub * 0.15, 2), round(sub * 1.15, 2), oid))


def next_invoice(con):
    n = con.execute("select max(cast(substr(invoice, 5) as integer)) from orders where invoice like 'INV-%'").fetchone()[0]
    return 'INV-%d' % ((n or 1000) + 1)


def due_for(d):
    d = date.fromisoformat(d)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, 20).isoformat()


# ------------------------------------------------------------------ orders

def orders_list(con, pos, opts, pairs):
    sql = 'select * from orders'
    if opts.get('all'):
        sql += ' where 1'
    else:
        sql += " where state not in ('delivered', 'cancelled')"
    if opt(opts, 'state'):
        sql += " and state = '%s'" % re.sub(r'\W', '', opt(opts, 'state'))
    if opts.get('hold'):
        sql += ' and hold is not null'
    rows = con.execute(sql + ' order by created desc limit 60').fetchall()
    if not rows:
        return 'No open orders.'
    out = []
    for o in rows:
        flag = ''
        if o['hold']:
            flag = '  HOLD: %s' % HOLD_LABEL.get(o['hold'], o['hold'])
        if o['stuck']:
            flag += '  STUCK at the 3PL since %s' % o['created']
        out.append('%-9s %-30s %-12s %s %10s%s' % (o['invoice'] or '-', o['customer'][:30], STATE_LABEL[o['state']],
                                                   o['created'], money(o['total']), flag))
    return '\n'.join(out)


def orders_show(con, pos, opts, pairs):
    o = order(con, ' '.join(pos))
    s = con.execute('select * from stores where id = ?', (o['store_id'],)).fetchone()
    out = ['%s  %s  [%s]' % (o['invoice'] or '(not invoiced)', o['customer'], STATE_LABEL[o['state']]),
           'order %s, asked %s by %s, method %s, ships from %s' % (o['id'], o['created'], o['requested_by'],
                                                                     o['method'], o['warehouse']),
           'deliver to: %s, %s, %s %s' % (s['address'], s['suburb'], s['city'], s['postcode'])]
    if s['registered_address']:
        out.append('  note: registered address is %s - not the shop. Deliver to the shop.' % s['registered_address'])
    for l in lines(con, o['id']):
        out.append('  %-6s x%-3d %-58s %s' % (l['sku'], l['qty'], l['name'][:58],
                                             'free' if l['free'] else money(l['unit'])))
    out.append('total %s incl GST, paid %s, due %s, invoice %s' % (money(o['total']), money(o['paid']), o['due'],
                                                                   o['invoice_status'] or '-'))
    if o['consignment']:
        out.append('3PL consignment %s%s' % (o['consignment'], ', tracking %s' % o['tracking'] if o['tracking'] else ''))
    if o['hold']:
        out.append('HOLD (%s): %s' % (HOLD_LABEL.get(o['hold'], o['hold']), o['hold_note']))
    if o['stuck']:
        out.append('STUCK: at the 3PL since %s with no dispatch. Chase the 3PL.' % o['created'])
    if o['cancel_reason']:
        out.append('cancelled: %s' % o['cancel_reason'])
    return '\n'.join(out)


def orders_report(con, pos, opts, pairs):
    open_ = con.execute("select * from orders where state not in ('delivered','cancelled')").fetchall()
    by = {}
    for o in open_:
        by.setdefault(o['state'], []).append(o)
    out = ['Open orders: %d' % len(open_)]
    for st in dbm.STATES[:-1]:
        if by.get(st):
            out.append('  %-13s %d  (%s)' % (STATE_LABEL[st], len(by[st]), ', '.join(
                (o['invoice'] or o['id']) for o in by[st][:6]) + (' ...' if len(by[st]) > 6 else '')))
    held = [o for o in open_ if o['hold']]
    if held:
        out.append('On hold:')
        out += ['  %s - %s' % (label(o), o['hold_note']) for o in held]
    stuck = [o for o in open_ if o['stuck']]
    if stuck:
        out.append('Stuck at the 3PL:')
        out += ['  %s since %s' % (label(o), o['created']) for o in stuck]
    owed = con.execute("select coalesce(sum(total - paid), 0) from orders where invoice_status = 'authorised' "
                       "and state != 'cancelled' and due < ?", (today(),)).fetchone()[0]
    out.append('Overdue across all customers: %s' % money(owed))
    return '\n'.join(out)


def orders_new(con, pos, opts, pairs):
    if not pos:
        raise OpsError('Usage: ops orders new <store> SKU=qty ... [--free SKU=qty] [--by name] [--method courier|pickup|van]')
    s = store(con, ' '.join(pos))
    free = [(k.upper(), int(v)) for f in opts.get('free', []) for k, v in [f.split('=')]] if opts.get('free') else []
    if not pairs and not free:
        raise OpsError('No lines. Give SKU=qty pairs, e.g. SPC01=4 SKC02=2.')
    south = s['region'] == 'south'
    method = opt(opts, 'method') or ('3pl_south' if south else 'courier')
    if method not in METHODS:
        raise OpsError('Method must be one of %s.' % ', '.join(sorted(METHODS)))
    d = today()
    n = con.execute('select count(*) from orders where id like ?', ('O%s-%%' % d[5:].replace('-', ''),)).fetchone()[0]
    oid = 'O%s-%02d' % (d[5:].replace('-', ''), n + 1)
    hold = 'address' if s['registered_address'] and not opt(opts, 'address-confirmed') else None
    con.execute('insert into orders (id, store_id, customer, created, requested_by, method, warehouse, due, state, '
                'hold, hold_note) values (?,?,?,?,?,?,?,?,?,?,?)',
                (oid, s['id'], s['name'], d, opt(opts, 'by', 'chat'), method,
                 'Christchurch' if south else 'Auckland', due_for(d), 'received', hold,
                 'Registered address differs from the shop - confirm where to deliver' if hold else ''))
    for sku, q in pairs:
        con.execute('insert into order_lines values (?,?,?,?,0)', (oid, sku, q, unit_price(con, s, sku)))
    for sku, q in free:
        product(con, sku)
        con.execute('insert into order_lines values (?,?,?,0,1)', (oid, sku, q))
    totals(con, oid)
    msg = 'Order %s for %s: %s.' % (oid, s['name'], ', '.join('%s x%d' % p for p in pairs + free))
    if hold:
        msg += ' On hold: the registered address (%s) is not the shop (%s). Confirm before sending.' % (
            s['registered_address'], s['address'])
    return msg


def orders_hold(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    t = opt(opts, 'type', 'manual')
    if t not in HOLD_LABEL:
        raise OpsError('Hold type is one of %s.' % ', '.join(HOLD_LABEL))
    con.execute('update orders set hold = ?, hold_note = ? where id = ?', (t, opt(opts, 'note', ''), o['id']))
    return '%s on hold: %s.' % (label(o), HOLD_LABEL[t])


def orders_unhold(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    con.execute("update orders set hold = null, hold_note = '' where id = ?", (o['id'],))
    return '%s released.' % label(o)


def orders_note(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    note = ' '.join(pos[1:])
    con.execute("update orders set hold_note = trim(coalesce(hold_note, '') || ' ' || ?) where id = ?", (note, o['id']))
    return 'Noted on %s.' % label(o)


def orders_method(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    m = pos[1] if len(pos) > 1 else ''
    if m not in METHODS:
        raise OpsError('Method must be one of %s.' % ', '.join(sorted(METHODS)))
    con.execute('update orders set method = ? where id = ?', (m, o['id']))
    return '%s will go by %s.' % (label(o), m)


def orders_mark(field, state):
    def run(con, pos, opts, pairs):
        o = order(con, pos[0] if pos else '')
        if o['state'] in ('received', 'invoiced', 'cancelled'):
            raise OpsError('%s has not been sent yet (%s).' % (label(o), STATE_LABEL[o['state']]))
        con.execute('update orders set state = ?, %s = ?, stuck = 0 where id = ?' % field, (state, today(), o['id']))
        return '%s marked %s.' % (label(o), state)
    return run


def orders_cancel(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    if o['state'] in ('shipped', 'delivered', 'partially_shipped'):
        raise OpsError('%s has already left the warehouse; it needs a return, not a cancel.' % label(o))
    reason = opt(opts, 'reason')
    if not reason:
        raise OpsError('Give a --reason.')
    con.execute("update orders set state = 'cancelled', cancel_reason = ? where id = ?", (reason, o['id']))
    return '%s cancelled: %s.' % (label(o), reason)


# ------------------------------------------------------------------ invoice (mock accounting)

def inv_match(con, pos, opts, pairs):
    q = ' '.join(pos)
    rows = con.execute('select * from stores where name like ? or owner like ? or company like ? or suburb like ? '
                       'order by name limit 15', tuple(['%' + q + '%'] * 4)).fetchall()
    if not rows:
        return 'No customer matches "%s".' % q
    return '\n'.join('%s  %-28s %-18s %s %s' % (r['id'], r['name'], r['suburb'], r['stage'], r['grade'] or '')
                     for r in rows)


def inv_contacts(con, pos, opts, pairs):
    s = store(con, ' '.join(pos))
    out = ['%s  %s' % (s['id'], s['name']), '%s, owner %s, %s, %s' % (s['company'], s['owner'], s['phone'], s['email']),
           'shop: %s, %s, %s %s' % (s['address'], s['suburb'], s['city'], s['postcode'])]
    if s['registered_address']:
        out.append('registered office: %s (NOT a delivery address)' % s['registered_address'])
    out.append('stage %s, grade %s, pays: %s, rep %s' % (s['stage'], s['grade'] or '-', s['pay_class'] or '-', s['rep']))
    agreed = json.loads(s['agreed_price'] or '{}')
    if agreed:
        out.append('agreed prices: %s' % ', '.join('%s %s' % (k, money(v)) for k, v in agreed.items()))
    return '\n'.join(out)


def inv_items(con, pos, opts, pairs):
    return '\n'.join('%-6s %-62s %s' % (p['sku'], p['name'][:62], money(p['price']))
                     for p in con.execute('select * from products order by sku'))


def inv_prices(con, pos, opts, pairs):
    """What this customer has actually been charged: invoice at that, not at list."""
    s = store(con, pos[0] if pos else '')
    sku = pos[1].upper() if len(pos) > 1 else None
    sql = ('select l.sku, l.unit, o.invoice, o.created from order_lines l join orders o on o.id = l.order_id '
           'where o.store_id = ? and l.free = 0 and o.invoice is not null')
    args = [s['id']]
    if sku:
        sql += ' and l.sku = ?'
        args.append(sku)
    rows = con.execute(sql + ' order by o.created desc limit 40', args).fetchall()
    agreed = json.loads(s['agreed_price'] or '{}')
    out = ['%s: agreed prices %s' % (s['name'], ', '.join('%s %s' % (k, money(v)) for k, v in agreed.items())
                                     if agreed else 'none (list price)')]
    seen = {}
    for r in rows:
        seen.setdefault(r['sku'], []).append(r)
    for k, rs in seen.items():
        out.append('  %s last %s on %s (%s); %d invoice(s)' % (k, money(rs[0]['unit']), rs[0]['invoice'],
                                                              rs[0]['created'], len(rs)))
    if not seen:
        out.append('  no invoiced history yet')
    return '\n'.join(out)


def inv_history(con, pos, opts, pairs):
    s = store(con, ' '.join(pos))
    rows = con.execute('select * from orders where store_id = ? order by created desc limit 12', (s['id'],)).fetchall()
    return '\n'.join('%-9s %s %-12s %10s paid %s' % (o['invoice'] or '-', o['created'], STATE_LABEL[o['state']],
                                                    money(o['total']), money(o['paid'])) for o in rows) or 'No orders.'


def inv_status(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    return '%s: %s, total %s, paid %s, due %s' % (label(o), o['invoice_status'] or 'not invoiced', money(o['total']),
                                                 money(o['paid']), o['due'])


def inv_owed(con, pos, opts, pairs):
    sql = ("select o.store_id, s.name, s.pay_class, sum(o.total - o.paid) owed, min(o.due) oldest, count(*) n "
           "from orders o join stores s on s.id = o.store_id where o.invoice_status = 'authorised' "
           "and o.state != 'cancelled' and o.total - o.paid > 0.005")
    args = []
    if pos:
        sql += ' and o.store_id = ?'
        args.append(store(con, ' '.join(pos))['id'])
    rows = con.execute(sql + ' group by 1 order by owed desc limit 25', args).fetchall()
    t = today()
    out = ['%-28s %10s  %2d inv  oldest due %s%s  [%s]' % (r['name'][:28], money(r['owed']), r['n'], r['oldest'],
                                                            ' OVERDUE' if r['oldest'] < t else '', r['pay_class'])
           for r in rows]
    total = sum(r['owed'] for r in rows)
    return '\n'.join(out + ['total %s' % money(total)]) if rows else 'Nothing owed.'


def inv_sales(con, pos, opts, pairs):
    days = int(pos[0]) if pos and pos[0].isdigit() else 30
    since = (date.today() - timedelta(days=days)).isoformat()
    r = con.execute("select count(*) n, coalesce(sum(total), 0) t from orders where created >= ? and "
                    "state != 'cancelled' and invoice is not null", (since,)).fetchone()
    top = con.execute("select l.sku, p.name, sum(l.qty) q from order_lines l join orders o on o.id = l.order_id "
                      "join products p using (sku) where o.created >= ? and o.state != 'cancelled' group by 1 "
                      "order by q desc limit 5", (since,)).fetchall()
    return '\n'.join(['Last %d days: %d invoices, %s incl GST' % (days, r['n'], money(r['t'])), 'Top lines:'] +
                     ['  %s x%d  %s' % (x['sku'], x['q'], x['name']) for x in top])


def inv_draft(con, pos, opts, pairs):
    """A DRAFT invoice. Nothing is owed until a person approves it."""
    oid = opt(opts, 'order')
    if oid:
        o = order(con, oid)
        if o['invoice']:
            raise OpsError('%s is already invoiced as %s. A new request is a new order.' % (o['id'], o['invoice']))
        if pairs:
            s = con.execute('select * from stores where id = ?', (o['store_id'],)).fetchone()
            con.execute('delete from order_lines where order_id = ? and free = 0', (o['id'],))
            for sku, q in pairs:
                con.execute('insert into order_lines values (?,?,?,?,0)', (o['id'], sku, q, unit_price(con, s, sku)))
    else:
        if not pos or not pairs:
            raise OpsError('Usage: ops invoice draft <store> SKU=qty ... or --order <order id>')
        msg = orders_new(con, pos, opts, pairs)
        o = con.execute('select * from orders order by rowid desc limit 1').fetchone()
    inv = next_invoice(con)
    con.execute("update orders set invoice = ?, invoice_status = 'draft', state = 'invoiced' where id = ?",
                (inv, o['id']))
    totals(con, o['id'])
    o = con.execute('select * from orders where id = ?', (o['id'],)).fetchone()
    priced = ', '.join('%s x%d @ %s' % (l['sku'], l['qty'], 'free' if l['free'] else money(l['unit']))
                       for l in lines(con, o['id']))
    return 'Draft %s for %s (order %s): %s. Total %s incl GST. Waiting for a person to approve it.' % (
        inv, o['customer'], o['id'], priced, money(o['total']))


def inv_approve(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    if o['invoice_status'] != 'draft':
        raise OpsError('%s is %s, not a draft.' % (label(o), o['invoice_status'] or 'not invoiced'))
    con.execute("update orders set invoice_status = 'authorised' where id = ?", (o['id'],))
    return '%s approved: %s owed by %s.' % (o['invoice'], money(o['total']), o['due'])


def inv_change(kind):
    def run(con, pos, opts, pairs):
        o = order(con, pos[0] if pos else '')
        if o['state'] in ('shipped', 'delivered', 'cancelled'):
            raise OpsError('%s is %s; change it with a credit note, not an edit.' % (label(o), STATE_LABEL[o['state']]))
        s = con.execute('select * from stores where id = ?', (o['store_id'],)).fetchone()
        if kind == 'due':
            con.execute('update orders set due = ? where id = ?', (pos[1], o['id']))
            return '%s now due %s.' % (o['invoice'], pos[1])
        if kind in ('qty', 'add'):
            for sku, q in pairs:
                if con.execute('select 1 from order_lines where order_id = ? and sku = ?', (o['id'], sku)).fetchone():
                    con.execute('update order_lines set qty = ? where order_id = ? and sku = ?', (q, o['id'], sku))
                else:
                    con.execute('insert into order_lines values (?,?,?,?,0)', (o['id'], sku, q, unit_price(con, s, sku)))
            con.execute('delete from order_lines where order_id = ? and qty <= 0', (o['id'],))
        elif kind == 'price':
            con.execute('update order_lines set unit = ? where order_id = ? and sku = ?',
                        (float(pos[2]), o['id'], pos[1].upper()))
        elif kind == 'swap':
            old, new = pos[1].upper(), pos[2].upper()
            product(con, new)
            con.execute('update order_lines set sku = ?, unit = ? where order_id = ? and sku = ?',
                        (new, unit_price(con, s, new), o['id'], old))
        totals(con, o['id'])
        t = con.execute('select total from orders where id = ?', (o['id'],)).fetchone()[0]
        return '%s changed (%s). New total %s.' % (o['invoice'], kind, money(t))
    return run


def inv_contact_edit(field):
    def run(con, pos, opts, pairs):
        s = store(con, pos[0] if pos else '')
        value = ' '.join(pos[1:])
        if not value:
            raise OpsError('Give the new %s.' % field)
        col = {'phone': 'phone', 'street': 'address', 'rename': 'name'}[field]
        con.execute('update stores set %s = ? where id = ?' % col, (value, s['id']))
        if field == 'street':
            con.execute("update stores set registered_address = '' where id = ?", (s['id'],))
        return '%s: %s set to %s.' % (s['id'], col, value)
    return run


# ------------------------------------------------------------------ wms (mock 3PL)

def wms_stock(con, pos, opts, pairs):
    sku = pos[0].upper() if pos else None
    bal = on_hand(con, sku)
    rows = sorted(bal.items())
    return '\n'.join('%-6s %-13s %5d' % (k[0], k[1], v) for k, v in rows) or 'No stock records.'


def wms_send(con, pos, opts, pairs):
    """Goods leave the building. Refuses anything that is not ready to go."""
    o = order(con, pos[0] if pos else '')
    if o['invoice_status'] != 'authorised':
        raise OpsError('%s is not approved yet (%s). Approve the invoice first.' % (label(o), o['invoice_status'] or 'no invoice'))
    if o['state'] != 'invoiced':
        raise OpsError('%s is %s, not waiting to be sent.' % (label(o), STATE_LABEL[o['state']]))
    if o['hold'] in ('address', 'manual'):
        raise OpsError('%s is on hold: %s. Resolve that first.' % (label(o), o['hold_note'] or HOLD_LABEL[o['hold']]))
    need = {}
    for l in lines(con, o['id']):
        for sku, q in parts(con, l['sku'], l['qty']):
            need[sku] = need.get(sku, 0) + q
    bal = on_hand(con, warehouse=o['warehouse'])
    short = ['%s needs %d, has %d' % (k, q, bal.get((k, o['warehouse']), 0))
             for k, q in need.items() if bal.get((k, o['warehouse']), 0) < q]
    if short:
        raise OpsError('Not enough stock in %s: %s. Hold it as `stock`, or send what there is as a separate order.'
                       % (o['warehouse'], '; '.join(short)))
    cons = '%s-%06d-OUT' % ('3PS' if o['warehouse'] == 'Christchurch' else '3PN',
                            int(o['invoice'][4:]) * 7 % 1000000)
    con.execute("update orders set state = 'at_3pl', consignment = ?, hold = case when hold = 'stock' then null "
                "else hold end where id = ?", (cons, o['id']))
    s = con.execute('select * from stores where id = ?', (o['store_id'],)).fetchone()
    return '%s sent to the %s 3PL as %s: %s. Delivering to %s, %s.' % (
        o['invoice'], o['warehouse'], cons, ', '.join('%s x%d' % kv for kv in need.items()), s['address'], s['suburb'])


def wms_status(con, pos, opts, pairs):
    o = order(con, pos[0] if pos else '')
    if not o['consignment']:
        return '%s has not been sent to the 3PL.' % label(o)
    st = 'stuck - no dispatch since %s' % o['created'] if o['stuck'] else STATE_LABEL[o['state']]
    return '%s: consignment %s, %s%s' % (o['invoice'], o['consignment'], st,
                                         ', tracking %s' % o['tracking'] if o['tracking'] else '')


def wms_note(con, pos, opts, pairs):
    if len(pos) < 2:
        raise OpsError('Usage: ops wms note <consignment or invoice> "text"')
    o = order(con, pos[0]) if not pos[0].endswith('-OUT') else \
        con.execute('select * from orders where consignment = ?', (pos[0],)).fetchone()
    if not o:
        raise OpsError('No consignment %s.' % pos[0])
    con.execute("update orders set hold_note = trim(coalesce(hold_note, '') || ' [3PL note] ' || ?) where id = ?",
                (' '.join(pos[1:]), o['id']))
    return 'Note added to %s.' % (o['consignment'] or o['invoice'])


# ------------------------------------------------------------------ stock ledger

def stock_show(con, pos, opts, pairs):
    """On hand per warehouse, last 30 days' sales, and days of cover where it is sold."""
    since = (date.today() - timedelta(days=30)).isoformat()
    sold = {(r['sku'], r['warehouse']): -r['q'] for r in con.execute(
        "select sku, warehouse, sum(qty) q from movements where type = 'Sale' and date >= ? group by 1, 2", (since,))}
    bal = on_hand(con)
    rows = []
    for p in con.execute("select * from products where pack != 'bundle' order by sku"):
        if pos and pos[0].upper() not in (p['sku'], p['flavour'].upper()):
            continue
        cells, low = [], False
        for wh, short in (('Auckland', 'AKL'), ('Christchurch', 'CHC')):
            have, s30 = bal.get((p['sku'], wh), 0), sold.get((p['sku'], wh), 0)
            cover = round(have / (s30 / 30)) if s30 else None
            low = low or (cover is not None and cover < 14)
            cells.append('%s %4d (%s)' % (short, have, '%dd' % cover if cover is not None else '-'))
        if opts.get('low') and not low:
            continue
        rows.append('%-6s %-44s %s%s' % (p['sku'], p['name'][:44], '  '.join(cells), '  LOW' if low else ''))
    return '\n'.join(rows) or 'Nothing low: every line has two weeks of cover or more.'


def stock_post(con, pos, opts, pairs):
    """Book the sale movements for an order the 3PL has dispatched."""
    o = order(con, pos[0] if pos else '')
    if o['state'] not in ('shipped', 'partially_shipped', 'delivered'):
        raise OpsError('%s has not been dispatched (%s); nothing to post.' % (label(o), STATE_LABEL[o['state']]))
    if con.execute("select 1 from movements where ref = ? and type = 'Sale'", (o['invoice'],)).fetchone():
        return '%s is already posted.' % o['invoice']
    n = con.execute('select count(*) from movements').fetchone()[0]
    for l in lines(con, o['id']):
        for sku, q in parts(con, l['sku'], l['qty']):
            n += 1
            con.execute('insert into movements values (?,?,?,?,?,?,?)',
                        ('MV%05d' % n, o['shipped'] or today(), sku, o['warehouse'], 'Sale', -q, o['invoice']))
    return 'Posted %s to the stock ledger.' % o['invoice']


def stock_adjust(con, pos, opts, pairs):
    if len(pos) < 3 or not opt(opts, 'reason'):
        raise OpsError('Usage: ops stock adjust <SKU> <Auckland|Christchurch> <+/-qty> --reason "..."')
    product(con, pos[0])
    n = con.execute('select count(*) from movements').fetchone()[0] + 1
    con.execute('insert into movements values (?,?,?,?,?,?,?)', ('MV%05d' % n, today(), pos[0].upper(), pos[1],
                                                                 'Stocktake', int(pos[2]), opt(opts, 'reason')))
    return 'Adjusted %s in %s by %s.' % (pos[0].upper(), pos[1], pos[2])


# ------------------------------------------------------------------ the rest

def api_write(con, pos, opts, pairs):
    return 'The demo has no external systems to write to; in production this sends the request in the spec.'


def auth_status(con, pos, opts, pairs):
    return 'accounting: connected (mock)\n3PL WMS: connected (mock)'


def readonly(con, pos, opts, pairs):
    return ('Query scripts run in production under a runner that cuts every write at the network layer. '
            'The public demo runs no visitor-supplied code, so use the commands instead.')


HELP = """ops orders   list [--all] [--hold] | show <q> | report | new <store> SKU=qty .. [--free SKU=qty] [--by name]
             hold <q> --type address|manual|stock|pickup --note ".." | unhold <q> | note <q> ".." | method <q> <m>
             shipped <q> | delivered <q> | cancel <q> --reason ".."
ops invoice  match <text> | contacts <store> | items | prices <store> [SKU] | history <store> | status <q>
             owed [store] | sales [days] | draft <store> SKU=qty .. | draft --order <order>
             approve <INV> | qty <INV> SKU=qty | add <INV> SKU=qty | price <INV> SKU <unit> | swap <INV> OLD NEW
             due <INV> YYYY-MM-DD | phone|street|rename <store> <value>
ops wms      stock [SKU] | send <INV> | status <q> | track <q> | note <consignment|INV> ".."
ops stock    show [SKU] [--low] | post <INV> | adjust <SKU> <warehouse> <qty> --reason ".."
<q> is an invoice (INV-1204 or 1204), an order id (O1209-01), or part of a shop name."""

COMMANDS = {
    ('orders', 'list'): orders_list, ('orders', 'show'): orders_show, ('orders', 'find'): orders_show,
    ('orders', 'report'): orders_report, ('orders', 'new'): orders_new, ('orders', 'hold'): orders_hold,
    ('orders', 'unhold'): orders_unhold, ('orders', 'note'): orders_note, ('orders', 'next'): orders_note,
    ('orders', 'method'): orders_method, ('orders', 'shipped'): orders_mark('shipped', 'shipped'),
    ('orders', 'delivered'): orders_mark('delivered', 'delivered'), ('orders', 'cancel'): orders_cancel,
    ('invoice', 'match'): inv_match, ('invoice', 'contacts'): inv_contacts, ('invoice', 'items'): inv_items,
    ('invoice', 'prices'): inv_prices, ('invoice', 'history'): inv_history, ('invoice', 'status'): inv_status,
    ('invoice', 'owed'): inv_owed, ('invoice', 'sales'): inv_sales, ('invoice', 'draft'): inv_draft,
    ('invoice', 'approve'): inv_approve, ('invoice', 'qty'): inv_change('qty'), ('invoice', 'add'): inv_change('add'),
    ('invoice', 'price'): inv_change('price'), ('invoice', 'swap'): inv_change('swap'),
    ('invoice', 'due'): inv_change('due'), ('invoice', 'phone'): inv_contact_edit('phone'),
    ('invoice', 'street'): inv_contact_edit('street'), ('invoice', 'rename'): inv_contact_edit('rename'),
    ('wms', 'stock'): wms_stock, ('wms', 'send'): wms_send, ('wms', 'status'): wms_status,
    ('wms', 'track'): wms_status, ('wms', 'note'): wms_note,
    ('stock', 'show'): stock_show, ('stock', 'find'): stock_show, ('stock', 'post'): stock_post,
    ('stock', 'adjust'): stock_adjust, ('api', 'write'): api_write, ('auth', 'status'): auth_status,
    ('auth', 'login'): auth_status,
}


def run(con, command):
    """Run one ops command against an open connection. Returns its text output; raises OpsError."""
    try:
        words = shlex.split(command)
    except ValueError as e:
        raise OpsError('Could not read the command: %s' % e)
    if words[:3] in (['python', '-m', 'ops'], ['python3', '-m', 'ops']):
        words = words[3:]
    elif words[:1] == ['ops']:
        words = words[1:]
    if not words or words[0] == 'help':
        return HELP
    if words[0] == 'readonly':
        return readonly(con, words[1:], {}, [])
    tool, verb = words[0], (words[1] if len(words) > 1 else 'help')
    if verb == 'help':
        return '\n'.join(l for l in HELP.splitlines() if l.startswith('ops ' + tool) or l.startswith(' '))
    fn = COMMANDS.get((tool, verb))
    if not fn:
        raise OpsError('Unknown command `ops %s %s`.\n%s' % (tool, verb, HELP))
    pos, opts, pairs = parse(words[2:])
    if opts.get('dry'):
        return 'Dry run: `%s` would run. Nothing written.' % command
    out = fn(con, pos, opts, pairs)
    con.commit()
    return out


def log(con, command, tier, outcome, by_who='', order_id=None, wait_seconds=None, actor='agent'):
    con.execute('insert into agent_log (at, order_id, actor, command, tier, outcome, by_who, wait_seconds) '
                'values (?,?,?,?,?,?,?,?)', (datetime.now().strftime('%Y-%m-%dT%H:%M'), order_id, actor, command,
                                             tier, outcome, by_who, wait_seconds))
    con.commit()
