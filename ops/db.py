"""
The sandbox database.

Every visitor to the public demo gets a private copy of this database, built
from data/seed/*.json, so whatever the agent does in one session - drafting an
invoice, sending an order to the 3PL, cancelling one - is visible on that
visitor's dashboard and nobody else's. Production ran against Xero and a 3PL's
WMS; here those are two tables and two mock adapters with the same verbs.

    python -m ops.db build var/demo.db      # fresh database from the seed
"""
import json
import os
import shutil
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.path.join(ROOT, 'data', 'seed')

SCHEMA = """
create table stores (
  id text primary key, name text not null, company text, owner text, phone text, email text,
  address text, suburb text, city text, postcode text, region text, lat real, lng real,
  stage text, grade text, pay_class text, rep text, registered_address text,
  agreed_price text default '{}', created text);
create table products (
  sku text primary key, name text not null, line text, pack text, flavour text, price real,
  barcode text, ships_as text);
create table orders (
  id text primary key, invoice text unique, store_id text references stores(id), customer text,
  created text, requested_by text, method text, warehouse text, subtotal real, gst real, total real,
  due text, state text, hold text, hold_note text, invoice_status text, shipped text, delivered text,
  consignment text, tracking text, cancel_reason text, stuck integer default 0, paid real default 0,
  paid_on text);
create table order_lines (
  order_id text references orders(id), sku text references products(sku), qty integer, unit real,
  free integer default 0);
create table movements (
  id text primary key, date text, sku text references products(sku), warehouse text, type text,
  qty integer, ref text);
create table agent_log (
  id integer primary key autoincrement, at text, order_id text, actor text, command text, tier text,
  outcome text, by_who text, wait_seconds integer);
create index orders_state on orders(state);
create index movements_sku on movements(sku, warehouse);
"""

STATES = ['received', 'invoiced', 'at_3pl', 'partially_shipped', 'shipped', 'delivered']
DONE = ('delivered', 'cancelled')


def load(name):
    with open(os.path.join(SEED, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def build(path):
    if os.path.exists(path):
        os.remove(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    for s in load('stores'):
        s = dict(s, agreed_price=json.dumps(s['agreed_price']))
        con.execute('insert into stores (%s) values (%s)' % (','.join(s), ','.join('?' * len(s))), list(s.values()))
    for p in load('products'):
        p = dict(p, ships_as=json.dumps(p['ships_as']) if p.get('ships_as') else None)
        con.execute('insert into products (%s) values (%s)' % (','.join(p), ','.join('?' * len(p))), list(p.values()))
    for o in load('orders'):
        lines = o.pop('lines')
        o['stuck'] = int(o['stuck'])
        con.execute('insert into orders (%s) values (%s)' % (','.join(o), ','.join('?' * len(o))), list(o.values()))
        con.executemany('insert into order_lines values (?,?,?,?,?)',
                        [(o['id'], l['sku'], l['qty'], l['unit'], int(bool(l.get('free')))) for l in lines])
    con.executemany('insert into movements values (:id,:date,:sku,:warehouse,:type,:qty,:ref)', load('movements'))
    con.executemany('insert into agent_log (at, order_id, actor, command, tier, outcome, by_who, wait_seconds) '
                    'values (:at,:order,:actor,:command,:tier,:outcome,:by,:wait)',
                    [dict(e, wait=e.get('wait_seconds')) for e in load('agent_log')])
    con.commit()
    con.close()
    return path


def sandbox(template, path):
    """A visitor's private copy of a database already built from the seed."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    shutil.copyfile(template, path)
    return path


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute('pragma foreign_keys = on')
    return con


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != 'build':
        sys.exit(__doc__)
    print(build(sys.argv[2]))
