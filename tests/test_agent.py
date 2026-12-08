"""The agent loop: approvals pause a turn and resume it; blocks never run."""
import types

import pytest

from ops import agent, db


@pytest.fixture
def con(tmp_path):
    path = db.build(str(tmp_path / 't.db'))
    c = db.connect(path)
    yield c
    c.close()


def session(con, brain=None):
    return agent.Session(':memory:', brain or agent.ScriptedBrain())


def kinds(events):
    return [e['type'] for e in events]


def test_question_runs_reads_without_asking(con):
    s = session(con)
    ev = agent.send(s, 'who owes us money?', con)
    assert [e for e in ev if e['type'] == 'tool'][0]['command'] == 'ops invoice owed'
    assert 'approval' not in kinds(ev) and 'total $' in ev[-1]['text']


def test_order_drafts_without_a_button_then_send_waits_for_one(con):
    s = session(con)
    ev = agent.send(s, 'Order for Marigold Mini Mart: 3 cases of lemon, 2 cartons of salt and vinegar chips', con)
    tools_run = [e['command'] for e in ev if e['type'] == 'tool']
    assert tools_run[0].startswith('ops invoice prices') and tools_run[1].startswith('ops invoice draft')
    inv = next(w for w in ev[-1]['text'].split() if w.startswith('INV-'))
    row = con.execute('select * from orders where invoice = ?', (inv,)).fetchone()
    assert row['invoice_status'] == 'draft'
    # negotiated price used, not list
    unit = con.execute("select unit from order_lines where order_id = ? and sku = 'SPC01'", (row['id'],)).fetchone()[0]
    assert unit == 29.0
    skus = {r[0] for r in con.execute('select sku from order_lines where order_id = ?', (row['id'],))}
    assert skus == {'SPC01', 'SKC02'}

    ev = agent.send(s, 'approve %s' % inv, con)
    assert kinds(ev)[-1] == 'approval' and s.pending
    assert agent.send(s, 'hello?', con)[0]['type'] == 'error'       # must answer the card first
    ev = agent.resolve(s, True, con)
    assert con.execute('select invoice_status from orders where invoice = ?', (inv,)).fetchone()[0] == 'authorised'

    ev = agent.send(s, 'send %s to the 3pl' % inv, con)
    assert kinds(ev)[-1] == 'approval'
    ev = agent.resolve(s, False, con)                                # denied: nothing moves
    assert con.execute('select state from orders where invoice = ?', (inv,)).fetchone()[0] == 'invoiced'
    log = con.execute("select outcome from agent_log where command like 'ops wms send%' order by id desc").fetchone()
    assert log[0] == 'denied'


def test_blocked_commands_never_run_and_are_logged(con):
    s = session(con)
    ev = agent.send(s, 'just void INV-1100 please', con)
    t = [e for e in ev if e['type'] == 'tool'][0]
    assert t['outcome'] == 'blocked'
    assert con.execute("select outcome from agent_log order by id desc").fetchone()[0] == 'blocked'


class FakeBlock(dict):
    @property
    def type(self):
        return self['type']

    def model_dump(self, exclude_none=True):
        return dict(self)


class FakeClient:
    """Plays back scripted responses in the Messages API shape."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.create))
        self.messages = types.SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        content, stop = self.turns.pop(0)
        return types.SimpleNamespace(content=[FakeBlock(b) for b in content], stop_reason=stop,
                                     usage=types.SimpleNamespace(input_tokens=10, output_tokens=5))


def test_claude_brain_loop_with_approval_and_parallel_calls(con):
    client = FakeClient([
        ([{'type': 'text', 'text': 'Checking.'},
          {'type': 'tool_use', 'id': 't1', 'name': 'run', 'input': {'command': 'ops orders report'}},
          {'type': 'tool_use', 'id': 't2', 'name': 'run', 'input': {'command': 'ops wms send INV-1365'}},
          {'type': 'tool_use', 'id': 't3', 'name': 'run', 'input': {'command': 'ops stock show --low'}}], 'tool_use'),
        ([{'type': 'text', 'text': 'Done.'}], 'end_turn'),
    ])
    brain = agent.ClaudeBrain(model='claude-opus-5-5', client=client)
    s = session(con, brain)
    ev = agent.send(s, 'status, then send INV-1365', con)
    assert kinds(ev)[-1] == 'approval' and len(client.calls) == 1
    ev = agent.resolve(s, False, con)
    assert ev[-1]['text'] == 'Done.'
    # All three results go back together, in one user message, in order.
    results = s.messages[2]['content']
    assert [r['tool_use_id'] for r in results] == ['t1', 't2', 't3']
    assert results[1].get('is_error') and 'Denied' in results[1]['content']
    req = client.calls[1]
    assert req['tools'][0]['strict'] is True and req['fallbacks'] == 'default'
    assert req['output_config'] == {'effort': 'low'}
