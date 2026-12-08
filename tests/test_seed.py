"""The demo data: deterministic, internally consistent, and plainly fictional."""
import importlib.util
import json
import os
import re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def seed(name):
    with open(os.path.join(ROOT, 'data', 'seed', name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def test_generator_is_deterministic(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('gen', os.path.join(ROOT, 'data', 'generate.py'))
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    monkeypatch.setattr(gen, 'OUT', str(tmp_path))
    gen.main()
    for name in ('stores', 'orders', 'movements', 'agent_log'):
        assert json.loads((tmp_path / (name + '.json')).read_text(encoding='utf-8')) == seed(name), name


def test_stock_never_goes_negative():
    bal = Counter()
    for m in sorted(seed('movements'), key=lambda m: (m['date'], m['id'])):
        bal[(m['sku'], m['warehouse'])] += m['qty']
        assert bal[(m['sku'], m['warehouse'])] >= 0, m


def test_orders_reference_real_rows_and_add_up():
    stores = {s['id'] for s in seed('stores')}
    skus = {p['sku'] for p in seed('products')}
    for o in seed('orders'):
        assert o['store_id'] in stores
        assert all(l['sku'] in skus for l in o['lines'])
        assert abs(sum(l['qty'] * l['unit'] for l in o['lines']) - o['subtotal']) < 0.01
        assert 0 <= o['paid'] <= o['total'] + 0.01
        if o['state'] == 'received':
            assert o['invoice'] is None


def test_contact_details_cannot_reach_anyone():
    for s in seed('stores'):
        assert s['email'].endswith('@example.com')
        assert 'DEMO' in s['phone']


def test_coordinates_are_in_new_zealand():
    for s in seed('stores'):
        assert -47.5 < s['lat'] < -34.0 and 166.0 < s['lng'] < 179.0


def test_no_email_outside_example_domains_anywhere_in_seed():
    text = ''.join(open(os.path.join(ROOT, 'data', 'seed', f), encoding='utf-8').read()
                   for f in os.listdir(os.path.join(ROOT, 'data', 'seed')))
    emails = set(re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+', text))
    assert all(e.endswith('@example.com') for e in emails), emails - {e for e in emails if e.endswith('@example.com')}
