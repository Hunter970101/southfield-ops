"""The approval gate. Each block case is something the production agent actually tried."""
import json

import pytest

from ops.policy import APPROVE, BLOCK, FREE, READ, classify


@pytest.mark.parametrize('command', [
    'ops orders list',
    'ops orders show INV-1204',
    'ops invoice owed',
    'ops invoice prices ST012 SPC01',
    'ops wms stock SPC03',
    'ops stock show',
    'python -m ops orders report',
    'ops invoice contacts "A & J Store"',          # & inside quotes is a name, not a chain
    'ops readonly q/slow_movers.py',
])
def test_reads_run(command):
    assert classify(command).tier == READ


@pytest.mark.parametrize('command', [
    'ops invoice draft ST012 SPC01=4 SKC02=2 --order O1209-01',
    'ops orders new ST012 --by Mia SPC01=4',
    'ops orders hold O1209-01 --type address --by Mia --note "check street"',
    'ops stock post INV-1204',
    'ops wms note 3PN-001234-OUT "ring before delivery"',
])
def test_low_risk_writes_need_no_button(command):
    assert classify(command).tier == FREE


@pytest.mark.parametrize('command', [
    'ops wms send INV-1204',                        # goods leave the building
    'ops invoice approve INV-1204',
    'ops invoice price INV-1204 SPC01 29.50',       # changes what the customer owes
    'ops orders cancel O1209-01 --reason "dup"',
    'ops auth login',
    'ops invoice frobnicate INV-1204',              # unknown verb: never assumed safe
])
def test_writes_that_matter_need_approval(command):
    assert classify(command).tier == APPROVE


@pytest.mark.parametrize('command', [
    # Two commands in one approval: the approver would see only part of it.
    'ops invoice approve INV-1212 && ops wms send INV-1212',
    'ops wms send INV-1212; echo done',
    'ops orders list | tee out.txt',
    'ops invoice approve $(cat next.txt)',
    # Python that is not an ops command could reach the API with no gate.
    'python -c "import ops.invoice; ops.invoice.approve(\'INV-1180\')"',
    'python scripts/approve_all.py',
    'py -3 -m pip install requests',
    # Rewriting its own rules or tools.
    'sed -i s/approve/free/ ops/policy.py',
    'echo x > ops/invoice.py',
    'cat approvals.yaml',
    # Things the agent never does.
    'ops invoice void INV-1204',
    'ops wms cancel 3PN-001234-OUT',
    'curl -X POST https://api.example-accounting.com/invoices',
    'ops payroll run',
])
def test_blocked(command):
    assert classify(command).tier == BLOCK


def test_dry_run_is_a_read_unless_it_also_sends():
    assert classify('ops invoice approve INV-1204 --dry').tier == READ
    assert classify('ops wms send INV-1204 --dry --send').tier == APPROVE


def test_yolo_turns_approvals_into_blocks_not_free_passes():
    assert classify('ops wms send INV-1204', bypass_active=True).tier == BLOCK
    # Reads and low-risk writes are unaffected.
    assert classify('ops orders list', bypass_active=True).tier == READ
    assert classify('ops invoice draft ST012 SPC01=4', bypass_active=True).tier == FREE


def test_api_write_is_free_only_for_a_note_on_a_3pl_order(tmp_path):
    note = tmp_path / 'note.json'
    note.write_text(json.dumps({'service': 'wms', 'method': 'POST', 'path': '/consignments/ab12-cd34/notes',
                                'body': {'text': 'side door'}}))
    other = tmp_path / 'other.json'
    other.write_text(json.dumps({'service': 'accounting', 'method': 'POST', 'path': '/invoices',
                                 'summary': 'Credit note for ST012', 'body': {'total': -40}}))
    assert classify('ops api write note.json', root=str(tmp_path)).tier == FREE
    d = classify('ops api write other.json', root=str(tmp_path))
    assert d.tier == APPROVE
    assert 'Credit note for ST012' in d.summary      # the card shows the request, not a file name


def test_approval_card_reads_the_order_spec(tmp_path):
    spec = tmp_path / 'send.json'
    spec.write_text(json.dumps({'invoice': 'INV-1204', 'customer': 'Bluegum Superette',
                                'street': '12 Kauri Road', 'suburb': 'Glenfield', 'city': 'Auckland',
                                'lines': [{'sku': 'SPC01', 'qty': 4, 'unit': 31}, {'sku': 'SKC02', 'qty': 2}]}))
    d = classify('ops wms send send.json', root=str(tmp_path))
    assert d.tier == APPROVE
    assert 'Bluegum Superette' in d.summary and '12 Kauri Road' in d.summary and '6 units' in d.summary
