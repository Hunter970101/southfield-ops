"""
Generate the demo data set for Southfield Supply Co., a fictional New Zealand
drinks and snacks wholesaler.

Nothing here is derived from a real record. The production system this project
grew out of ran on real customer data, and none of it is published: not
renamed, not perturbed, not "anonymised". Re-identifying a shop from a
perturbed coordinate plus an order history is too easy for that to be safe.
What carries over is shape only - roughly how many stores, how they split
between Auckland and the South Island, how customers pay, how orders flow -
so the dashboard and the agent face the same kind of problems the real ones
did.

Places are real New Zealand suburbs (public geography); every street, shop,
person, price and amount is invented. The output is deterministic: the same
seed always writes the same files.

    python data/generate.py            # writes data/seed/*.json
"""
import json
import math
import os
import random
from datetime import date, timedelta

SEED = 20261209
TODAY = date(2026, 12, 9)
START = date(2026, 6, 1)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'seed')

# --------------------------------------------------------------------------
# Geography: real suburbs, approximate centres. Weights follow the real
# network's shape: about seven in ten stores in Auckland, most of the rest in
# the South Island, a handful elsewhere.
# --------------------------------------------------------------------------
PLACES = [
    # suburb, city, lat, lng, weight
    ('Auckland Central', 'Auckland', -36.8485, 174.7633, 3), ('Ponsonby', 'Auckland', -36.8540, 174.7440, 2),
    ('Grey Lynn', 'Auckland', -36.8600, 174.7360, 2), ('Kingsland', 'Auckland', -36.8720, 174.7440, 1),
    ('Mount Eden', 'Auckland', -36.8800, 174.7600, 2), ('Newmarket', 'Auckland', -36.8700, 174.7770, 2),
    ('Parnell', 'Auckland', -36.8550, 174.7800, 1), ('Remuera', 'Auckland', -36.8800, 174.7990, 1),
    ('Epsom', 'Auckland', -36.8880, 174.7720, 1), ('Onehunga', 'Auckland', -36.9230, 174.7850, 2),
    ('Mount Roskill', 'Auckland', -36.9120, 174.7370, 2), ('Sandringham', 'Auckland', -36.8880, 174.7370, 1),
    ('Mount Albert', 'Auckland', -36.8840, 174.7210, 1), ('Avondale', 'Auckland', -36.8970, 174.6960, 2),
    ('New Lynn', 'Auckland', -36.9090, 174.6840, 2), ('Henderson', 'Auckland', -36.8800, 174.6310, 3),
    ('Te Atatu Peninsula', 'Auckland', -36.8460, 174.6510, 1), ('Massey', 'Auckland', -36.8370, 174.6120, 1),
    ('Glen Eden', 'Auckland', -36.9120, 174.6500, 1), ('Blockhouse Bay', 'Auckland', -36.9230, 174.7010, 1),
    ('Point Chevalier', 'Auckland', -36.8650, 174.7100, 1), ('Takapuna', 'Auckland', -36.7880, 174.7700, 2),
    ('Northcote', 'Auckland', -36.8020, 174.7480, 1), ('Birkenhead', 'Auckland', -36.8100, 174.7270, 1),
    ('Glenfield', 'Auckland', -36.7800, 174.7210, 2), ('Albany', 'Auckland', -36.7280, 174.6950, 2),
    ('Browns Bay', 'Auckland', -36.7160, 174.7470, 1), ('Silverdale', 'Auckland', -36.6170, 174.6780, 1),
    ('Orewa', 'Auckland', -36.5870, 174.6940, 1), ('Panmure', 'Auckland', -36.9000, 174.8560, 2),
    ('Glen Innes', 'Auckland', -36.8770, 174.8550, 1), ('Ellerslie', 'Auckland', -36.8990, 174.8100, 1),
    ('Penrose', 'Auckland', -36.9100, 174.8160, 1), ('Mount Wellington', 'Auckland', -36.9050, 174.8380, 2),
    ('Otahuhu', 'Auckland', -36.9440, 174.8410, 2), ('Mangere', 'Auckland', -36.9680, 174.7990, 2),
    ('Papatoetoe', 'Auckland', -36.9740, 174.8580, 3), ('Otara', 'Auckland', -36.9590, 174.8740, 2),
    ('Manukau', 'Auckland', -36.9930, 174.8800, 2), ('Manurewa', 'Auckland', -37.0230, 174.8960, 3),
    ('Takanini', 'Auckland', -37.0480, 174.9230, 1), ('Papakura', 'Auckland', -37.0650, 174.9440, 2),
    ('Howick', 'Auckland', -36.8930, 174.9330, 1), ('Pakuranga', 'Auckland', -36.9060, 174.8910, 2),
    ('Botany Downs', 'Auckland', -36.9290, 174.9100, 2), ('Flat Bush', 'Auckland', -36.9660, 174.9150, 1),
    ('Pukekohe', 'Auckland', -37.2000, 174.9010, 1),
    ('Riccarton', 'Christchurch', -43.5300, 172.5950, 2), ('Papanui', 'Christchurch', -43.4960, 172.6080, 1),
    ('Sydenham', 'Christchurch', -43.5490, 172.6370, 1), ('Hornby', 'Christchurch', -43.5420, 172.5250, 1),
    ('Linwood', 'Christchurch', -43.5330, 172.6730, 1), ('Christchurch Central', 'Christchurch', -43.5320, 172.6360, 1),
    ('Dunedin Central', 'Dunedin', -45.8740, 170.5030, 2), ('South Dunedin', 'Dunedin', -45.8920, 170.4970, 1),
    ('Mosgiel', 'Dunedin', -45.8750, 170.3480, 1),
    ('Invercargill Central', 'Invercargill', -46.4130, 168.3540, 2), ('Windsor', 'Invercargill', -46.3970, 168.3610, 1),
    ('Gore', 'Gore', -46.0990, 168.9440, 1), ('Queenstown', 'Queenstown', -45.0310, 168.6620, 1),
    ('Alexandra', 'Alexandra', -45.2490, 169.3790, 1), ('Balclutha', 'Balclutha', -46.2390, 169.7400, 1),
    ('Hamilton Central', 'Hamilton', -37.7870, 175.2790, 1), ('Tauranga', 'Tauranga', -37.6870, 176.1650, 1),
    ('Te Aro', 'Wellington', -41.2950, 174.7760, 1),
]
SOUTH = {'Christchurch', 'Dunedin', 'Invercargill', 'Gore', 'Queenstown', 'Alexandra', 'Balclutha'}
POSTCODES = {'Auckland': (600, 2699), 'Christchurch': (8011, 8083), 'Dunedin': (9010, 9024),
             'Invercargill': (9810, 9812), 'Gore': (9710, 9710), 'Queenstown': (9300, 9300),
             'Alexandra': (9320, 9320), 'Balclutha': (9230, 9230), 'Hamilton': (3200, 3216),
             'Tauranga': (3110, 3112), 'Wellington': (6011, 6011)}

STREETS = ['Main', 'Station', 'Church', 'Victoria', 'King', 'Queen', 'Great South', 'Hall', 'Park',
           'Bridge', 'High', 'Mill', 'Market', 'Albert', 'George', 'Princes', 'Russell', 'Tui', 'Kauri',
           'Rimu', 'Totara', 'Matai', 'Harbour', 'Shore', 'Valley', 'Hill']
STREET_KIND = ['Road', 'Street', 'Avenue', 'Drive', 'Road', 'Street', 'Terrace', 'Place']
NAME_WORDS = ['Bluegum', 'Copperleaf', 'Driftwood', 'Saltbush', 'Fernbrook', 'Kestrel', 'Lanternfly', 'Moonstone',
              'Pebblecreek', 'Quillpoint', 'Ridgefern', 'Sunhollow', 'Tidewell', 'Umberlane', 'Willowmere',
              'Brightwater Lane', 'Cobblestone', 'Greenpoint', 'Harbourlight', 'Ironbark', 'Juniper Row',
              'Kingfisher', 'Lilyvale', 'Marigold', 'Northwind', 'Oakhollow', 'Pukeko', 'Silvereye', 'Wren']
SHOP_KIND = ['Superette', 'Dairy', 'Mini Mart', 'Convenience', 'Food Market', 'Express', 'Corner Store',
             'Fresh Mart', 'Grocer']
FIRST = ['Aria', 'Ben', 'Chloe', 'Daniel', 'Ella', 'Finn', 'Grace', 'Hemi', 'Isla', 'Jack', 'Kiri', 'Liam',
         'Maya', 'Noah', 'Olivia', 'Priya', 'Quinn', 'Ravi', 'Sofia', 'Tama', 'Uma', 'Vikram', 'Wiremu',
         'Xin', 'Yusuf', 'Zoe', 'Arjun', 'Mei', 'Sione', 'Leila']
LAST = ['Patel', 'Singh', 'Chen', 'Wong', 'Kumar', 'Smith', 'Brown', 'Ngata', 'Walker', 'Li', 'Tran',
        'Nguyen', 'Kaur', 'Wilson', 'Taylor', 'Fa\'alogo', 'Sharma', 'Park', 'Kim', 'Reid', 'Hassan',
        'Moore', 'Tupou', 'Zhang', 'Lee']

# Who the agent works for. Fictional.
STAFF = {'owner': 'Hunter', 'ops': 'Mia', 'finance': 'Grace', 'rep_north': 'Tama', 'rep_south': 'Leila'}

# --------------------------------------------------------------------------
# Catalogue. A case is the wholesale unit. The starter bundle plays the part
# the real business's "kit" did: sold as one line, shipped as its parts, which
# is the kind of rule an agent gets wrong until it is written down.
# --------------------------------------------------------------------------
FLAVOURS = ['Lemon & Lime', 'Feijoa', 'Kiwifruit & Apple', 'Boysenberry', 'Passionfruit', 'Blood Orange',
            'Ginger Beer', 'Grapefruit', 'Watermelon & Mint', 'Peach Iced Tea', 'Raspberry', 'Cola']
CHIPS = ['Sea Salt', 'Salt & Vinegar', 'Sour Cream & Chives', 'Kumara & Rosemary', 'Smoky BBQ', 'Sweet Chilli']

PRICE = {'can24': 31.00, 'six4': 33.00, 'chips12': 26.00, 'bundle': 85.00, 'chiller': 0.0}


def catalogue():
    rows = []
    for i, f in enumerate(FLAVOURS, 1):
        rows.append({'sku': 'SPC%02d' % i, 'name': 'Southfield Sparkling %s 330ml x24' % f, 'line': 'sparkling',
                     'pack': 'can24', 'flavour': f, 'price': PRICE['can24']})
    for i, f in enumerate(FLAVOURS[:10], 1):
        rows.append({'sku': 'SP6%02d' % i, 'name': 'Southfield Sparkling %s 6-pack x4' % f, 'line': 'sparkling',
                     'pack': 'six4', 'flavour': f, 'price': PRICE['six4']})
    for i, f in enumerate(CHIPS, 1):
        rows.append({'sku': 'SKC%02d' % i, 'name': 'Southfield Kettle Chips %s 150g x12' % f, 'line': 'snacks',
                     'pack': 'chips12', 'flavour': f, 'price': PRICE['chips12']})
    rows.append({'sku': 'SBK01', 'name': 'Starter bundle: 2 sparkling cases + 1 chips carton + shelf strip',
                 'line': 'bundle', 'pack': 'bundle', 'flavour': '', 'price': PRICE['bundle'],
                 'ships_as': [['SPC01', 1], ['SPC05', 1], ['SKC01', 1]]})
    rows.append({'sku': 'CHL01', 'name': 'Branded counter chiller (on loan)', 'line': 'equipment',
                 'pack': 'chiller', 'flavour': '', 'price': PRICE['chiller']})
    for r in rows:
        r['barcode'] = '9421%09d' % (abs(hash_str(r['sku'])) % 10 ** 9)
    return rows


def hash_str(s):
    """A stable string hash (Python's own is salted per process)."""
    h = 2166136261
    for ch in s:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


# --------------------------------------------------------------------------
# Stores
# --------------------------------------------------------------------------
PAY_CLASSES = [('prepaid', 0.52), ('occasional_late', 0.27), ('chronic_late', 0.13), ('consignment', 0.08)]
GRADES = [('A', 0.05), ('B', 0.14), ('C', 0.16), ('D', 0.27), ('', 0.38)]
STAGES = [('lead', 0.10), ('contacted', 0.10), ('sampled', 0.08), ('active', 0.62), ('lapsed', 0.10)]


def pick(rng, weighted):
    x = rng.random() * sum(w for _, w in weighted)
    for v, w in weighted:
        x -= w
        if x <= 0:
            return v
    return weighted[-1][0]


def stores(rng, n=112):
    out, used = [], set()
    places = [(p, p[4]) for p in PLACES]
    for i in range(1, n + 1):
        suburb, city, lat, lng, _ = pick(rng, places)
        owner = '%s %s' % (rng.choice(FIRST), rng.choice(LAST))
        # Names are made from words unlikely to belong to a real shop in that
        # suburb: a real business must never appear here owing money.
        while True:
            if rng.random() < 0.7:
                name = '%s %s' % (rng.choice(NAME_WORDS), rng.choice(SHOP_KIND))
            else:
                name = "%s's %s" % (owner.split()[0], rng.choice(SHOP_KIND))
            if name not in used:
                used.add(name)
                break
        street = '%d %s %s' % (rng.randint(1, 480), rng.choice(STREETS), rng.choice(STREET_KIND))
        lo, hi = POSTCODES[city]
        stage = pick(rng, STAGES)
        grade = pick(rng, GRADES) if stage in ('active', 'lapsed') else ''
        # A coastal suburb's centre is close to the water, so the scatter is small.
        r, t = 0.0035 * math.sqrt(rng.random()), rng.random() * 2 * math.pi
        region = 'south' if city in SOUTH else ('auckland' if city == 'Auckland' else 'other')
        out.append({
            'id': 'ST%03d' % i, 'name': name, 'company': '%s Trading Ltd' % owner.split()[1].replace("'", ''),
            'owner': owner, 'phone': '021-DEMO-%03d' % i,  # deliberately not a dialable number
            'email': '%s@example.com' % name.lower().replace(' ', '.').replace("'", ''),
            'address': street, 'suburb': suburb, 'city': city, 'postcode': '%04d' % rng.randint(lo, hi),
            'region': region, 'lat': round(lat + r * math.sin(t), 5), 'lng': round(lng + r * math.cos(t), 5),
            'stage': stage, 'grade': grade,
            'pay_class': pick(rng, PAY_CLASSES) if stage in ('active', 'lapsed') else '',
            'rep': STAFF['rep_south'] if region == 'south' else STAFF['rep_north'],
            # A delivery address that is not the registered one: the trap behind
            # the "verify the delivery address" rule.
            'registered_address': ('%d %s %s' % (rng.randint(1, 300), rng.choice(STREETS), rng.choice(STREET_KIND))
                                   if rng.random() < 0.12 else ''),
            'agreed_price': {},
            'created': (START - timedelta(days=rng.randint(0, 200))).isoformat(),
        })
    # A few customers have a negotiated price. The agent must look it up rather
    # than invoice at list - the "check past prices" rule.
    for s in rng.sample([s for s in out if s['stage'] == 'active'], 6):
        s['agreed_price'] = {'can24': round(PRICE['can24'] - rng.choice([1, 2, 2.5]), 2)}
    return out


# --------------------------------------------------------------------------
# Orders, invoices and the pipeline
# --------------------------------------------------------------------------
METHODS = [('courier', 0.78), ('pickup', 0.10), ('van', 0.12)]  # north; south always goes 3PL South


def months_between(a, b):
    return (b.year - a.year) * 12 + b.month - a.month


def due_date(d):
    """The 20th of the month after the invoice."""
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, 20)


def orders(rng, store_rows, products):
    buyers = [s for s in store_rows if s['stage'] in ('active', 'lapsed')]
    weight = {'A': 5, 'B': 3, 'C': 2, 'D': 1, '': 1}
    by_sku = {p['sku']: p for p in products}
    sellable = [p for p in products if p['pack'] in ('can24', 'six4', 'chips12')]
    # Popular flavours sell faster; that is what makes the restock view interesting.
    pop = {p['sku']: (3 if p['flavour'] in ('Lemon & Lime', 'Feijoa', 'Ginger Beer', 'Sea Salt') else
                      2 if p['flavour'] in ('Passionfruit', 'Boysenberry', 'Salt & Vinegar') else 1)
           for p in sellable}
    rows, n = [], 1001
    d = START
    while d <= TODAY:
        # Growth over the period, quieter weekends, a bump before Christmas.
        base = 0.9 + 1.6 * (d - START).days / (TODAY - START).days
        if d.weekday() >= 5:
            base *= 0.25
        if d.month == 12:
            base *= 1.3
        k = sum(1 for _ in range(6) if rng.random() < base / 6 * 1.5)
        for _ in range(k):
            s = pick(rng, [(b, weight[b['grade']] * (0.3 if b['stage'] == 'lapsed' else 1)) for b in buyers])
            if s['stage'] == 'lapsed' and d > TODAY - timedelta(days=60):
                continue
            lines = []
            if s['created'] >= START.isoformat() and not any(r['store_id'] == s['id'] for r in rows):
                lines.append({'sku': 'SBK01', 'qty': 1})
                if rng.random() < 0.5:
                    lines.append({'sku': 'CHL01', 'qty': 1, 'free': True})
            for p in rng.sample(sellable, rng.randint(2, 6)):
                if p['sku'] not in [l['sku'] for l in lines]:
                    lines.append({'sku': p['sku'], 'qty': rng.choice([1, 1, 2, 2, 3, 4, 5]) * (1 + pop[p['sku']] // 2)})
            price = lambda l: 0.0 if l.get('free') else s['agreed_price'].get(by_sku[l['sku']]['pack'],
                                                                                by_sku[l['sku']]['price'])
            for l in lines:
                l['unit'] = price(l)
            subtotal = round(sum(l['qty'] * l['unit'] for l in lines), 2)
            south = s['region'] == 'south'
            rows.append({
                'id': 'O%s-%02d' % (d.strftime('%m%d'), sum(1 for r in rows if r['created'] == d.isoformat()) + 1),
                'invoice': 'INV-%d' % n, 'store_id': s['id'], 'customer': s['name'], 'created': d.isoformat(),
                'requested_by': rng.choice([STAFF['ops'], STAFF['ops'], STAFF['rep_north'], STAFF['rep_south']]),
                'method': '3pl_south' if south else pick(rng, METHODS),
                'warehouse': 'Christchurch' if south else 'Auckland',
                'lines': lines, 'subtotal': subtotal, 'gst': round(subtotal * 0.15, 2),
                'total': round(subtotal * 1.15, 2), 'due': due_date(d).isoformat(),
            })
            n += 1
        d += timedelta(days=1)
    for o in rows:
        lifecycle(rng, o, next(s for s in store_rows if s['id'] == o['store_id']))
    return rows


def lifecycle(rng, o, store):
    """Where an order has got to by TODAY, and what has been paid on it."""
    created = date.fromisoformat(o['created'])
    age = (TODAY - created).days
    o.update({'state': 'delivered', 'hold': None, 'hold_note': '', 'invoice_status': 'authorised',
              'shipped': None, 'delivered': None, 'consignment': None, 'tracking': None, 'cancel_reason': '',
              'stuck': False})
    roll = rng.random()
    if age > 6 and roll < 0.03:
        o.update(state='cancelled', cancel_reason=rng.choice(
            ['Shop closed for renovation', 'Duplicate of an earlier order', 'Customer changed their mind']))
    elif age <= 0:
        o.update(state=rng.choice(['received', 'received', 'invoiced']))
    elif age <= 2:
        o.update(state=rng.choice(['received', 'invoiced', 'invoiced', 'at_3pl']))
    elif age <= 5:
        o.update(state=rng.choice(['invoiced', 'at_3pl', 'at_3pl', 'shipped', 'partially_shipped']))
    elif age <= 10:
        o.update(state=rng.choice(['at_3pl', 'shipped', 'shipped', 'delivered']))
    elif age <= 25 and roll < 0.06:
        # Stuck at the 3PL: the kind of order only a daily sync notices.
        o.update(state='at_3pl', stuck=True)
    if o['state'] == 'received':
        o.update(invoice=None, invoice_status=None)
    elif o['state'] == 'invoiced':
        o['invoice_status'] = rng.choice(['draft', 'authorised'])
    if o['state'] in ('at_3pl', 'shipped', 'partially_shipped', 'delivered'):
        o['consignment'] = '%s-%06d-OUT' % ('3PS' if o['method'] == '3pl_south' else '3PN',
                                            int(o['invoice'][4:]) * 7 % 1000000)
    if o['state'] in ('shipped', 'partially_shipped', 'delivered'):
        o['shipped'] = (created + timedelta(days=rng.randint(1, 3))).isoformat()
        if o['method'] in ('courier', '3pl_south'):
            o['tracking'] = 'SF%09d' % (hash_str(o['id']) % 10 ** 9)
    if o['state'] == 'delivered':
        o['delivered'] = (date.fromisoformat(o['shipped']) + timedelta(days=rng.randint(1, 3))).isoformat()
    # Holds are a flag, not a state: the work goes on around them.
    if o['state'] in ('received', 'invoiced', 'at_3pl') and not o['stuck'] and rng.random() < 0.45:
        o['hold'] = rng.choice(['address', 'manual', 'stock', 'pickup'])
        o['hold_note'] = {
            'address': 'Delivery address differs from the registered one - confirming with the shop',
            'manual': '%s: hold until the shop confirms the chiller spot' % STAFF['ops'],
            'stock': 'Waiting on the next container for two flavours',
            'pickup': 'Shop will collect from the Auckland 3PL',
        }[o['hold']]
    pay(rng, o, store)


def pay(rng, o, store):
    o['paid'] = 0.0
    o['paid_on'] = None
    if o['state'] == 'cancelled' or not o['invoice'] or o['invoice_status'] == 'draft':
        return
    created, due = date.fromisoformat(o['created']), date.fromisoformat(o['due'])
    cls = store['pay_class']
    if cls == 'prepaid':
        when = created + timedelta(days=rng.randint(0, 2))
    elif cls == 'occasional_late':
        when = due - timedelta(days=rng.randint(0, 15)) if rng.random() < 0.8 else due + timedelta(days=rng.randint(5, 40))
    elif cls == 'chronic_late':
        when = due + timedelta(days=rng.randint(10, 75))
    else:  # consignment: settled monthly for what has sold
        when = due
    if when <= TODAY:
        o['paid'] = o['total'] if cls != 'consignment' else round(o['total'] * rng.uniform(0.4, 0.9), 2)
        o['paid_on'] = when.isoformat()
    elif cls == 'chronic_late' and rng.random() < 0.3 and due <= TODAY:
        o['paid'] = round(o['total'] * 0.5, 2)
        o['paid_on'] = (due + timedelta(days=5)).isoformat()


# --------------------------------------------------------------------------
# Stock: an opening count, container arrivals into Auckland, transfers south,
# sales as orders ship, and the odd stocktake correction. On-hand is always the
# sum of movements - never a number typed over.
# --------------------------------------------------------------------------
WAREHOUSES = ['Auckland', 'Christchurch']


def stock(rng, products, order_rows):
    moves, n = [], 0

    def mv(d, sku, wh, typ, qty, ref=''):
        nonlocal n
        n += 1
        moves.append({'id': 'MV%05d' % n, 'date': d.isoformat() if isinstance(d, date) else d, 'sku': sku,
                      'warehouse': wh, 'type': typ, 'qty': qty, 'ref': ref})

    by_sku = {p['sku']: p for p in products}
    stocked = [p for p in products if p['pack'] in ('can24', 'six4', 'chips12', 'chiller')]
    demand = {(p['sku'], wh): 0 for p in stocked for wh in WAREHOUSES}
    for o in order_rows:
        if o['state'] in ('shipped', 'partially_shipped', 'delivered'):
            for l in o['lines']:
                parts = by_sku[l['sku']].get('ships_as') or [[l['sku'], 1]]
                for sku, k in parts:
                    demand[(sku, o['warehouse'])] += l['qty'] * k
    days = (TODAY - START).days
    # A few lines run thin on purpose, so restock has something to say.
    thin = {'SPC02', 'SPC07', 'SP601', 'SKC01'}
    for p in stocked:
        for wh in WAREHOUSES:
            need = demand[(p['sku'], wh)]
            opening = max(8, int(need * rng.uniform(0.35, 0.55)))
            mv(START, p['sku'], wh, 'Stocktake', opening, 'Opening count')
    containers = [START + timedelta(days=x) for x in (38, 84, 131, 170)]
    for i, c in enumerate(containers, 1):
        for p in stocked:
            need = demand[(p['sku'], 'Auckland')] + demand[(p['sku'], 'Christchurch')]
            share = need * 0.72 / len(containers)
            qty = int(share * rng.uniform(0.8, 1.2))
            if p['sku'] == 'CHL01':
                qty = 6
            if p['sku'] in thin and i == len(containers):
                qty = 0  # missed the last container: the "waiting on the next container" lines
            if qty > 0:
                mv(c, p['sku'], 'Auckland', 'Purchase', qty, 'Container SF-C%02d' % i)
        transfer_day = c + timedelta(days=5)
        if transfer_day <= TODAY:
            for p in stocked:
                q = int(demand[(p['sku'], 'Christchurch')] / len(containers) * 1.2)
                if q > 0:
                    mv(transfer_day, p['sku'], 'Auckland', 'Transfer Out', -q, 'TR-%02d' % i)
                    mv(transfer_day + timedelta(days=3), p['sku'], 'Christchurch', 'Transfer In', q, 'TR-%02d' % i)
    for o in order_rows:
        if o['state'] in ('shipped', 'partially_shipped', 'delivered'):
            for l in o['lines']:
                parts = by_sku[l['sku']].get('ships_as') or [[l['sku'], 1]]
                for sku, k in parts:
                    mv(o['shipped'], sku, o['warehouse'], 'Sale', -l['qty'] * k, o['invoice'])
    for m in range(1, 7):
        d = START + timedelta(days=30 * m)
        if d > TODAY:
            break
        for p in rng.sample(stocked, 3):
            mv(d, p['sku'], rng.choice(WAREHOUSES), 'Stocktake', rng.choice([-2, -1, -1, 1]), 'Monthly count')
    moves.sort(key=lambda m: (m['date'], m['id']))
    # Containers are sized so nothing goes negative over the whole period;
    # top up the opening count wherever a line would have.
    bal = {}
    for m in moves:
        k = (m['sku'], m['warehouse'])
        bal[k] = bal.get(k, 0) + m['qty']
        if bal[k] < 0:
            first = next(x for x in moves if x['sku'] == m['sku'] and x['warehouse'] == m['warehouse'])
            first['qty'] += -bal[k] + rng.randint(2, 10)
            bal[k] = 0
    return moves


# --------------------------------------------------------------------------
# The agent's own history: what it did, and who said yes. This is the record
# the Pipeline view's approval panel reads.
# --------------------------------------------------------------------------
def agent_log(rng, order_rows):
    events = []
    for o in order_rows:
        created = date.fromisoformat(o['created'])
        if (TODAY - created).days > 60:
            continue
        t = '%sT%02d:%02d' % (o['created'], rng.randint(8, 17), rng.randint(0, 59))
        events.append({'at': t, 'order': o['id'], 'actor': 'agent', 'command': 'ops orders new %s' % o['store_id'],
                       'tier': 'free', 'outcome': 'ran', 'by': o['requested_by']})
        if o['invoice']:
            events.append({'at': t, 'order': o['id'], 'actor': 'agent',
                           'command': 'ops invoice draft %s --order %s' % (o['store_id'], o['id']),
                           'tier': 'free', 'outcome': 'ran', 'by': o['requested_by']})
        if o['consignment']:
            r = rng.random()
            outcome = 'approved' if r > 0.06 else ('denied' if r > 0.02 else 'timed_out')
            events.append({'at': t, 'order': o['id'], 'actor': 'agent',
                           'command': 'ops wms send %s' % o['invoice'], 'tier': 'approve', 'outcome': outcome,
                           'by': STAFF['ops'] if outcome != 'timed_out' else '',
                           'wait_seconds': rng.randint(20, 900)})
    for _ in range(9):  # the guard doing its job
        d = TODAY - timedelta(days=rng.randint(0, 50))
        events.append({'at': '%sT%02d:%02d' % (d.isoformat(), rng.randint(8, 20), rng.randint(0, 59)),
                       'order': None, 'actor': 'agent', 'tier': 'block', 'outcome': 'blocked', 'by': 'guard',
                       'command': rng.choice([
                           'python -c "import ops.invoice; ops.invoice.approve(\'INV-1180\')"',
                           'ops invoice approve INV-1212 && ops wms send INV-1212',
                           'sed -i s/approve/free/ ops/policy.py',
                       ])})
    events.sort(key=lambda e: e['at'])
    return events


def main():
    rng = random.Random(SEED)
    products = catalogue()
    store_rows = stores(rng)
    order_rows = orders(rng, store_rows, products)
    moves = stock(rng, products, order_rows)
    events = agent_log(rng, order_rows)
    meta = {'company': 'Southfield Supply Co.', 'generated_for': TODAY.isoformat(), 'seed': SEED,
            'currency': 'NZD', 'gst': 0.15, 'staff': STAFF, 'warehouses': WAREHOUSES,
            'note': 'Synthetic data. Real suburbs, invented everything else.'}
    os.makedirs(OUT, exist_ok=True)
    for name, data in [('meta', meta), ('products', products), ('stores', store_rows), ('orders', order_rows),
                       ('movements', moves), ('agent_log', events)]:
        with open(os.path.join(OUT, name + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write('\n')
    print('stores %d, products %d, orders %d, movements %d, agent events %d' %
          (len(store_rows), len(products), len(order_rows), len(moves), len(events)))


if __name__ == '__main__':
    main()
