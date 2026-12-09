"""The web demo: dashboard data, detail endpoints, and dashboard buttons going through the same gate."""
import os

import pytest

os.environ['SOUTHFIELD_BRAIN'] = 'scripted'


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SOUTHFIELD_VAR', str(tmp_path))
    import importlib
    import server.app as app_module
    importlib.reload(app_module)
    from fastapi.testclient import TestClient
    with TestClient(app_module.app) as c:
        yield c


def ready_invoice(state):
    return next(o['invoice'] for o in state['open_orders']
                if o['state'] == 'invoiced' and o['invoice_status'] == 'authorised' and not o['hold'])


def test_state_has_every_view(client):
    s = client.get('/api/state').json()
    for key in ('kpis', 'revenue', 'orders', 'open_orders', 'receivables', 'aging', 'stock', 'stores', 'agent', 'session'):
        assert key in s
    assert len(s['orders']) > len(s['open_orders'])


def test_details(client):
    s = client.get('/api/state').json()
    o = s['open_orders'][0]
    order = client.get('/api/order/' + o['id']).json()
    assert order['order']['id'] == o['id'] and order['lines'] and order['store']['id'] == o['store_id']
    assert client.get('/api/store/' + o['store_id']).json()['orders']
    sku = client.get('/api/sku/SKC01').json()
    assert set(sku['series']) == {'Auckland', 'Christchurch'}
    assert client.get('/api/order/NOPE').status_code == 404


def test_approve_tier_button_asks_first(client):
    s = client.get('/api/state').json()
    stock = {r['sku']: r['warehouses']['Auckland']['on_hand'] for r in s['stock']}
    inv = next(o['invoice'] for o in s['open_orders']
               if o['state'] == 'invoiced' and o['invoice_status'] == 'authorised' and not o['hold']
               and o['warehouse'] == 'Auckland' and all(stock.get(l['sku'], 99) >= l['qty'] for l in o['lines']))
    first = client.post('/api/run', json={'command': 'ops wms send ' + inv}).json()
    assert first['needs_confirm'] and inv in first['summary']
    assert client.get('/api/order/' + inv).json()['order']['state'] == 'invoiced'
    done = client.post('/api/run', json={'command': 'ops wms send ' + inv, 'confirmed': True}).json()
    assert done['ok'], done
    order = client.get('/api/order/' + inv).json()
    assert order['order']['state'] == 'at_3pl'
    assert any(e['by_who'] == 'you (dashboard)' and e['outcome'] == 'approved' for e in order['events'])


def test_blocked_command_never_runs_even_confirmed(client):
    inv = ready_invoice(client.get('/api/state').json())
    r = client.post('/api/run', json={'command': 'ops invoice void ' + inv, 'confirmed': True}).json()
    assert r['tier'] == 'block' and not r['ok']
    assert client.get('/api/order/' + inv).json()['order']['state'] == 'invoiced'


def test_free_button_runs_and_failures_say_why(client):
    s = client.get('/api/state').json()
    o = next(o for o in s['open_orders'] if not o['hold'])
    r = client.post('/api/run', json={'command': 'ops orders hold %s --type manual --note "call first"' % o['id']}).json()
    assert r['ok'] and r['tier'] == 'free'
    assert client.get('/api/order/' + o['id']).json()['order']['hold'] == 'manual'
    draft = next(x for x in s['open_orders'] if x['invoice_status'] == 'draft')
    r = client.post('/api/run', json={'command': 'ops wms send ' + draft['invoice'], 'confirmed': True}).json()
    assert not r['ok'] and 'approve' in r['output'].lower()


def test_store_edit_and_address_confirmation(client):
    s = client.get('/api/state').json()
    sid = s['stores'][0]['id']
    assert set(client.post('/api/store/' + sid, json={'grade': 'B', 'phone': '021-DEMO-777'}).json()['changed']) <= {'grade', 'phone'}
    store = client.get('/api/store/' + sid).json()['store']
    assert store['grade'] == 'B' and store['phone'] == '021-DEMO-777'
    assert client.post('/api/store/' + sid, json={'stage': 'gone'}).status_code == 400
    unconfirmed = next(x['id'] for x in s['stores'] if client.get('/api/store/' + x['id']).json()['store']['registered_address'])
    client.post('/api/store/' + unconfirmed, json={'confirm_address': True})
    assert client.get('/api/store/' + unconfirmed).json()['store']['registered_address'] == ''
