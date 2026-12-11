"""Swapping the model: the OpenAI-compatible brain, choosing a brain from the environment, the scripted
brain in Chinese, and the .env loader. The gate and the loop are the same whichever brain runs."""
import json

import pytest

from ops import agent, db, env


@pytest.fixture
def con(tmp_path):
    path = db.build(str(tmp_path / 't.db'))
    c = db.connect(path)
    yield c
    c.close()


def call(id_, command):
    return {'id': id_, 'type': 'function', 'function': {'name': 'run', 'arguments': json.dumps({'command': command})}}


class FakeChat:
    """Plays back chat-completions replies and keeps the requests."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, payload):
        self.requests.append(json.loads(json.dumps(payload)))
        content, calls, finish = self.replies.pop(0)
        msg = {'role': 'assistant', 'content': content}
        if calls:
            msg['tool_calls'] = calls
        return {'choices': [{'message': msg, 'finish_reason': finish}]}


def test_openai_compatible_brain_runs_the_same_loop_and_gate(con):
    chat = FakeChat([
        ('Checking.', [call('c1', 'ops orders report'), call('c2', 'ops wms send INV-1365'),
                       call('c3', 'ops stock show --low')], 'tool_calls'),
        ('好的，不发了。', None, 'stop'),
    ])
    brain = agent.OpenAICompatBrain('https://example.test/v1', 'sk-test', 'qwen-plus', post=chat)
    s = agent.Session(':memory:', brain)
    s.lang = 'zh'
    ev = agent.send(s, 'status, then send INV-1365', con)
    assert ev[-1]['type'] == 'approval' and len(chat.requests) == 1
    ev = agent.resolve(s, False, con)
    assert ev[-1] == {'type': 'text', 'text': '好的，不发了。'}

    req = chat.requests[1]
    assert req['model'] == 'qwen-plus' and req['tools'][0]['function']['name'] == 'run'
    assert req['messages'][0]['role'] == 'system' and 'Simplified Chinese' in req['messages'][0]['content']
    assistant = req['messages'][2]
    assert [c['id'] for c in assistant['tool_calls']] == ['c1', 'c2', 'c3']
    results = req['messages'][3:]
    assert [m['role'] for m in results] == ['tool', 'tool', 'tool']
    assert [m['tool_call_id'] for m in results] == ['c1', 'c2', 'c3']
    assert results[1]['content'].startswith('ERROR: Denied')
    # The denied send never ran.
    assert con.execute("select outcome from agent_log where command like 'ops wms send%' order by id desc").fetchone()[0] == 'denied'


def test_openai_compatible_brain_blocks_like_any_other(con):
    chat = FakeChat([('', [call('c1', 'ops invoice void INV-1100')], 'tool_calls'), ('Not allowed.', None, 'stop')])
    s = agent.Session(':memory:', agent.OpenAICompatBrain('https://example.test/v1', 'k', 'm', post=chat))
    ev = agent.send(s, 'void INV-1100', con)
    assert [e['outcome'] for e in ev if e['type'] == 'tool'] == ['blocked']
    assert chat.requests[1]['messages'][-1]['content'].startswith('ERROR: Refused by the approval gate')


def test_bad_tool_arguments_become_an_empty_command_the_gate_refuses(con):
    bad = {'id': 'c1', 'type': 'function', 'function': {'name': 'run', 'arguments': '{not json'}}
    chat = FakeChat([('', [bad], 'tool_calls'), ('Sorry.', None, 'stop')])
    s = agent.Session(':memory:', agent.OpenAICompatBrain('https://example.test/v1', 'k', 'm', post=chat))
    ev = agent.send(s, 'hi', con)
    assert [e['outcome'] for e in ev if e['type'] == 'tool'] == ['blocked']


def test_brain_repr_never_shows_the_key():
    brain = agent.OpenAICompatBrain('https://example.test/v1', 'sk-secret-123', 'm')
    assert 'sk-secret' not in repr(brain)


@pytest.mark.parametrize('environ, kind, label', [
    ({}, 'scripted', 'scripted'),
    ({'SOUTHFIELD_PROVIDER': 'qwen', 'SOUTHFIELD_API_KEY': 'k'}, 'model', 'qwen3.8-max'),
    ({'SOUTHFIELD_PROVIDER': 'deepseek', 'SOUTHFIELD_API_KEY': 'k'}, 'model', 'deepseek-chat'),
    ({'SOUTHFIELD_PROVIDER': 'qwen', 'SOUTHFIELD_API_KEY': 'k', 'SOUTHFIELD_MODEL': 'qwen-max'}, 'model', 'qwen-max'),
    ({'SOUTHFIELD_PROVIDER': 'kimi', 'SOUTHFIELD_API_KEY': 'k', 'SOUTHFIELD_BASE_URL': 'https://api.moonshot.cn/v1',
      'SOUTHFIELD_MODEL': 'kimi-latest'}, 'model', 'kimi-latest'),
    ({'SOUTHFIELD_PROVIDER': 'qwen'}, 'scripted', 'scripted'),                       # no key
    ({'SOUTHFIELD_PROVIDER': 'openai', 'SOUTHFIELD_API_KEY': 'k'}, 'scripted', 'scripted'),   # no model
    ({'SOUTHFIELD_PROVIDER': 'qwen', 'SOUTHFIELD_API_KEY': 'k', 'SOUTHFIELD_BRAIN': 'scripted'}, 'scripted', 'scripted'),
])
def test_make_brain_reads_the_environment(environ, kind, label):
    brain = agent.make_brain(env=environ)
    assert brain.name == kind and brain.label == label


def test_qwen_presets_point_at_dashscope():
    assert agent.make_brain(env={'SOUTHFIELD_PROVIDER': 'qwen', 'SOUTHFIELD_API_KEY': 'k'}).url == \
        'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions'
    assert 'dashscope-intl' in agent.make_brain(env={'SOUTHFIELD_PROVIDER': 'qwen-intl', 'SOUTHFIELD_API_KEY': 'k'}).url


def test_scripted_brain_takes_a_chinese_order(con):
    s = agent.Session(':memory:', agent.ScriptedBrain())
    s.lang = 'zh'
    ev = agent.send(s, '给 Marigold Mini Mart 下单：柠檬汽水 3 箱，盐醋薯片 2 箱', con)
    cmds = [e['command'] for e in ev if e['type'] == 'tool']
    assert cmds[0] == 'ops invoice prices "Marigold Mini Mart"'
    assert cmds[1] == 'ops invoice draft "Marigold Mini Mart" SPC01=3 SKC02=2'
    assert ev[0]['text'] == '先查 Marigold Mini Mart 以前的成交价。'
    inv = next(w for w in ev[-1]['text'].replace('"', ' ').split() if w.startswith('INV-'))
    ev = agent.send(s, '%s 发货' % inv, con)
    assert ev[0]['text'] == '发给 3PL 之前，先核对 %s。' % inv


@pytest.mark.parametrize('text, command', [
    ('谁欠我们钱？', 'ops invoice owed'),
    ('哪些货快没了？', 'ops stock show --low'),
    ('给我今天的订单报告', 'ops orders report'),
    ('作废 INV-1100', 'ops invoice void INV-1100'),
])
def test_scripted_brain_reads_the_chinese_examples(con, text, command):
    s = agent.Session(':memory:', agent.ScriptedBrain())
    ev = agent.send(s, text, con)
    assert [e['command'] for e in ev if e['type'] == 'tool'][0] == command


def test_env_file_fills_gaps_only(tmp_path, monkeypatch):
    f = tmp_path / '.env'
    f.write_text('# comment\nSOUTHFIELD_PROVIDER=qwen\nSOUTHFIELD_API_KEY=\nexport SOUTHFIELD_MODEL="qwen-max"\n'
                 'SOUTHFIELD_BASE_URL=https://kept\n', encoding='utf-8')
    for k in ('SOUTHFIELD_PROVIDER', 'SOUTHFIELD_API_KEY', 'SOUTHFIELD_MODEL'):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv('SOUTHFIELD_BASE_URL', 'https://from-shell')
    env.load(str(f))
    import os
    assert os.environ['SOUTHFIELD_PROVIDER'] == 'qwen' and os.environ['SOUTHFIELD_MODEL'] == 'qwen-max'
    assert 'SOUTHFIELD_API_KEY' not in os.environ                       # empty value means unset
    assert os.environ['SOUTHFIELD_BASE_URL'] == 'https://from-shell'     # the shell wins
