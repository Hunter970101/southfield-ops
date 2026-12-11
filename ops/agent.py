"""
The agent loop, with the approval gate in the middle of it.

The model has one tool, `run`, which takes an ops command - the same way the
production bot works in its chat gateway: it writes a command, the gate reads
the command, and a person approving sees exactly that command. Every call
goes through `ops.policy.classify`:

    read / free  run at once, result goes back to the model
    block        not run; the refusal goes back to the model as an error,
                 with the road that works
    approve      the loop stops and an approval card is shown. The turn
                 resumes when a person presses Allow or Deny - possibly
                 minutes and several HTTP requests later - which is why the
                 conversation lives in a Session object, not on the stack.

The harness - the tool, the gate, the sandbox and the system prompt - is fixed.
The model is a part you swap. Three brains drive the same loop:

    ClaudeBrain        the Claude API (Messages API, manual tool loop).
    OpenAICompatBrain  any chat-completions API that speaks OpenAI's tool
                       calling: OpenAI, DeepSeek, Qwen (Alibaba DashScope),
                       Kimi, GLM and the like, chosen by base URL and model.
    ScriptedBrain      a small deterministic stand-in that understands a few
                       kinds of request, in English or Chinese. Used for
                       keyless demos and for tests, so the gate, the cards and
                       the dashboard can be exercised without spending a token.

The conversation is kept in the Messages API shape; the OpenAI-compatible
brain translates it on the way out and back. Which brain runs is set by
environment variables (see `make_brain`), read from `.env` if present.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid

from . import policy, tools

MAX_STEPS = 12          # model calls per user message
MAX_TOOL_OUTPUT = 6000  # characters of command output sent back to the model

SYSTEM = """You are the operations assistant for Southfield Supply Co., a New Zealand wholesaler of drinks and snacks to dairies, superettes and convenience stores. You work in the team's chat: you look things up, open orders, draft invoices, send orders to the third-party warehouse (3PL) and keep the stock ledger.

How to reply
- Keep it short and lead with the answer. Write invoice numbers, SKUs and amounts exactly.
- Say where a fact came from (accounting, 3PL, stock ledger). If you are not sure, say so; never invent a number.

How to work
- You act only through the `run` tool, one ops command per call. Never join commands with ; && | or redirects, and never run Python or shell: those are refused.
- Questions: run read commands and answer. Orders: `ops invoice draft` creates a DRAFT, which a person still approves, so draft without asking once the customer and lines are clear.
- Before drafting, run `ops invoice prices <store>` and charge what that customer has been charged before: some have a negotiated price.
- Before sending to the 3PL, check the delivery address with `ops invoice contacts <store>`. A registered office is not a delivery address.
- Pack sizes: a "case" of a drink is the 330ml x24 case (SPC..); 6-packs (SP6..) only when someone says 6-pack. Chips come in one carton size (SKC..).
- Stock does not stop a draft: draft what was asked and say which lines are short. Whether it ships, and from where, is decided at the send.
- SBK01 (starter bundle) is invoiced as one line and ships as its parts; CHL01 (counter chiller) is free and goes on as --free CHL01=1.
- If something is missing (which shop, which flavour, how many), ask for everything missing in one message rather than one question at a time.
- Some commands need a person to press Allow: approving an invoice, sending to the 3PL, changing an issued invoice, cancelling an order. Before you run one, say in one line what it will do (customer, invoice, lines, total, address). If it is denied or times out, stop and ask; do not try another way.
- Never void or delete an invoice and never email a customer. If a new standing rule is agreed in chat, reply that it is noted for the owner to confirm, and follow it for this conversation.

Commands
""" + tools.HELP

LANGUAGE = {
    'en': '\nLanguage: reply in English unless the person writes in another language.',
    'zh': ('\nLanguage: the dashboard is set to Chinese. Reply in Simplified Chinese even when the message is in '
           'English. Keep commands, invoice numbers, SKUs, store names and amounts exactly as they are.'),
}


def system_prompt(lang='en'):
    return SYSTEM + LANGUAGE.get(lang, LANGUAGE['en'])


RUN_TOOL = {
    'name': 'run',
    'description': ('Run one Southfield ops command and get its output. One command per call; it must start '
                    'with `ops`. Writes that move goods or money wait for a person to approve them.'),
    'input_schema': {
        'type': 'object',
        'properties': {'command': {'type': 'string', 'description': 'The ops command, e.g. `ops orders report`.'}},
        'required': ['command'],
        'additionalProperties': False,
    },
    'strict': True,
}


class Session:
    """One visitor's conversation, sandbox and any approval waiting on them."""

    def __init__(self, db_path, brain):
        self.id = uuid.uuid4().hex
        self.db_path = db_path
        self.brain = brain
        self.messages = []          # Messages API shape, as plain dicts
        self.pending = None         # {'block': tool_use, 'decision': Decision, 'asked_at': t}
        self.queue = []             # tool_use blocks still to run in the current assistant turn
        self.results = []           # tool_result blocks collected for the current assistant turn
        self.user_turns = 0
        self.lang = 'en'            # the dashboard's language: 'en' or 'zh'
        self.created = time.time()


def _event(kind, **kw):
    return dict(kw, type=kind)


def _text_of(blocks):
    return '\n'.join(b['text'] for b in blocks if b.get('type') == 'text' and b.get('text', '').strip())


def send(session, text, con):
    """A new message from the visitor. Returns the UI events of the turn."""
    if session.pending:
        return [_event('error', text='Answer the approval card first: Allow or Deny.')]
    session.user_turns += 1
    session.messages.append({'role': 'user', 'content': text})
    return _loop(session, con)


def resolve(session, allow, con, approver='visitor'):
    """The visitor pressed Allow or Deny on the pending card."""
    p = session.pending
    if not p:
        return [_event('error', text='Nothing is waiting for approval.')]
    session.pending = None
    block = p['block']
    command = block['input'].get('command', '')
    waited = int(time.time() - p['asked_at'])
    events = []
    if allow:
        out, ok = _execute(con, command)
        tools.log(con, command, policy.APPROVE, 'approved' if ok else 'failed', approver, wait_seconds=waited)
        events.append(_event('tool', command=command, tier=policy.APPROVE, outcome='approved', output=out, ok=ok))
        session.results.append(_result(block, out, not ok))
    else:
        tools.log(con, command, policy.APPROVE, 'denied', approver, wait_seconds=waited)
        events.append(_event('tool', command=command, tier=policy.APPROVE, outcome='denied', output='', ok=False))
        session.results.append(_result(block, 'Denied by %s. Stop and ask what they want instead; do not retry '
                                              'another way.' % approver, True))
    events += _drain(session, con)
    if session.pending:
        return events
    return events + _loop(session, con, resume=True)


def _result(block, content, is_error=False):
    r = {'type': 'tool_result', 'tool_use_id': block['id'], 'content': content[:MAX_TOOL_OUTPUT] or '(no output)'}
    if is_error:
        r['is_error'] = True
    return r


def _execute(con, command):
    try:
        return tools.run(con, command), True
    except tools.OpsError as e:
        return 'Error: %s' % e, False


def _preview(con, command):
    """For a command on an order, the order itself: the approver reads what they are saying yes to."""
    m = re.match(r'\s*ops\s+(invoice|wms|orders)\s+\w+\s+(\S+)', command)
    if not m or m.group(2).endswith('.json'):
        return ''
    try:
        return tools.run(con, 'ops orders show %s' % m.group(2))
    except tools.OpsError:
        return ''


def _drain(session, con):
    """Run queued tool calls until one needs approval or the queue is empty."""
    events = []
    while session.queue:
        block = session.queue.pop(0)
        command = (block.get('input') or {}).get('command', '')
        d = policy.classify(command)
        if d.tier == policy.BLOCK:
            tools.log(con, command, policy.BLOCK, 'blocked', 'guard')
            events.append(_event('tool', command=command, tier=d.tier, outcome='blocked', output=d.reason, ok=False))
            session.results.append(_result(block, 'Refused by the approval gate: ' + d.reason, True))
        elif d.tier == policy.APPROVE:
            d = policy.Decision(d.tier, d.reason, _preview(con, command) or d.summary)
            session.pending = {'block': block, 'decision': d, 'asked_at': time.time()}
            events.append(_event('approval', command=command, summary=d.summary, reason=d.reason))
            return events
        else:
            out, ok = _execute(con, command)
            if d.tier == policy.FREE:
                tools.log(con, command, policy.FREE, 'ran' if ok else 'failed', 'agent')
            events.append(_event('tool', command=command, tier=d.tier, outcome='ran', output=out, ok=ok))
            session.results.append(_result(block, out, not ok))
    return events


def _loop(session, con, resume=False):
    events = []
    if resume and session.results:
        session.messages.append({'role': 'user', 'content': session.results})
        session.results = []
    for _ in range(MAX_STEPS):
        try:
            blocks, stop = session.brain.respond(session.messages, lang=session.lang)
        except Exception as e:  # the model being unavailable is not the visitor's fault
            events.append(_event('error', text='The model is unavailable right now (%s). Try again, or switch to the '
                                               'scripted demo.' % type(e).__name__))
            return events
        session.messages.append({'role': 'assistant', 'content': blocks})
        text = _text_of(blocks)
        if text:
            events.append(_event('text', text=text))
        if stop == 'refusal':
            events.append(_event('error', text='The model declined this request.'))
            return events
        uses = [b for b in blocks if b.get('type') == 'tool_use']
        if stop != 'tool_use' or not uses:
            return events
        session.queue = list(uses)
        events += _drain(session, con)
        if session.pending:
            return events
        session.messages.append({'role': 'user', 'content': session.results})
        session.results = []
    events.append(_event('error', text='Stopped after %d steps without finishing.' % MAX_STEPS))
    return events


# ---------------------------------------------------------------------------
# Brains
# ---------------------------------------------------------------------------

class ClaudeBrain:
    """The Claude API. One `run` tool; the loop above owns execution and approvals."""

    name = 'claude'

    def __init__(self, model=None, effort=None, client=None, spend=None, api_key=None):
        if client is None:
            import anthropic
            client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.client = client
        self.model = model or os.environ.get('SOUTHFIELD_MODEL', 'claude-opus-5-5')
        self.effort = effort or os.environ.get('SOUTHFIELD_EFFORT', 'low')
        self.spend = spend
        self.label = self.model

    def respond(self, messages, lang='en'):
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            system=[{'type': 'text', 'text': system_prompt(lang), 'cache_control': {'type': 'ephemeral'}}],
            tools=[RUN_TOOL],
            messages=messages,
            output_config={'effort': self.effort},
        )
        if self.model in ('claude-opus-5-5', 'claude-opus-5', 'claude-sonnet-5-5', 'claude-fable-5-1',
                          'claude-fable-5-2'):
            # On a policy decline, the API re-runs the request on a fallback model.
            resp = self.client.beta.messages.create(betas=['server-side-fallback-2026-07-01'], fallbacks='default',
                                                    **kwargs)
        else:
            resp = self.client.messages.create(**kwargs)
        if self.spend:
            self.spend(resp.usage)
        # Thinking blocks and all are passed back unchanged on the next request.
        blocks = [b.model_dump(exclude_none=True) for b in resp.content if b.type != 'fallback']
        return blocks, resp.stop_reason


class ModelError(Exception):
    """The model API answered with an error. The message never contains the key."""


class OpenAICompatBrain:
    """Any chat-completions API with OpenAI-style tool calling.

    The loop above keeps the conversation in the Messages API shape (text,
    tool_use and tool_result blocks). This brain turns it into chat messages
    (assistant `tool_calls`, `tool` role results) for the request, and turns
    the reply back into blocks, so the loop, the gate and the approval cards
    do not know which model is behind them.
    """
    name = 'model'
    RETRY = (429, 500, 502, 503, 504)

    def __init__(self, base_url, api_key, model, post=None, timeout=120, max_tokens=4000):
        self.url = base_url.rstrip('/') + '/chat/completions'
        self.api_key = api_key
        self.model = model
        self.label = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self._post = post or self._http_post
        self.n = 0

    def __repr__(self):  # never show the key
        return 'OpenAICompatBrain(%r, %r)' % (self.url, self.model)

    def _http_post(self, payload):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        for attempt in range(3):
            req = urllib.request.Request(self.url, data=data, method='POST', headers={
                'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.api_key})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode('utf-8'))
            except urllib.error.HTTPError as e:
                if e.code in self.RETRY and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                try:
                    detail = json.loads(e.read().decode('utf-8', 'replace'))
                    detail = (detail.get('error') or {}).get('message') or detail.get('message') or ''
                except Exception:
                    detail = ''
                raise ModelError('HTTP %d from the model API%s' % (e.code, (': ' + str(detail)[:300]) if detail else ''))
            except urllib.error.URLError as e:
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise ModelError('Could not reach the model API: %s' % e.reason)

    @staticmethod
    def to_chat(messages, system):
        """Messages API shape -> chat-completions messages."""
        out = [{'role': 'system', 'content': system}]
        for m in messages:
            c = m['content']
            if m['role'] == 'user':
                if isinstance(c, str):
                    out.append({'role': 'user', 'content': c})
                    continue
                for b in c:
                    if b.get('type') == 'tool_result':
                        body = b['content'] if isinstance(b['content'], str) else json.dumps(b['content'])
                        out.append({'role': 'tool', 'tool_call_id': b['tool_use_id'],
                                    'content': ('ERROR: ' + body) if b.get('is_error') else body})
                    elif b.get('type') == 'text':
                        out.append({'role': 'user', 'content': b['text']})
                continue
            if isinstance(c, str):
                out.append({'role': 'assistant', 'content': c})
                continue
            msg = {'role': 'assistant', 'content': _text_of(c)}
            calls = [{'id': b['id'], 'type': 'function',
                      'function': {'name': b['name'], 'arguments': json.dumps(b.get('input') or {}, ensure_ascii=False)}}
                     for b in c if b.get('type') == 'tool_use']
            if calls:
                msg['tool_calls'] = calls
            out.append(msg)
        return out

    def from_chat(self, resp):
        """A chat-completions reply -> (blocks, stop_reason) in the Messages API shape."""
        if resp.get('error'):
            raise ModelError(str((resp['error'] or {}).get('message', 'error'))[:300])
        choice = (resp.get('choices') or [{}])[0]
        msg = choice.get('message') or {}
        blocks = []
        if (msg.get('content') or '').strip():
            blocks.append({'type': 'text', 'text': msg['content']})
        for call in msg.get('tool_calls') or []:
            fn = call.get('function') or {}
            try:
                args = json.loads(fn.get('arguments') or '{}')
            except ValueError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            self.n += 1
            blocks.append({'type': 'tool_use', 'id': call.get('id') or 'call_%04d' % self.n,
                           'name': fn.get('name') or 'run', 'input': {'command': str(args.get('command', ''))}})
        if any(b['type'] == 'tool_use' for b in blocks):
            stop = 'tool_use'
        else:
            stop = {'length': 'max_tokens', 'content_filter': 'refusal'}.get(choice.get('finish_reason'), 'end_turn')
        return blocks, stop

    def respond(self, messages, lang='en'):
        tool = {'type': 'function', 'function': {'name': RUN_TOOL['name'], 'description': RUN_TOOL['description'],
                                                 'parameters': RUN_TOOL['input_schema']}}
        payload = {'model': self.model, 'messages': self.to_chat(messages, system_prompt(lang)),
                   'tools': [tool], 'tool_choice': 'auto', 'max_tokens': self.max_tokens}
        return self.from_chat(self._post(payload))


# Base URL and default model for the providers people most often have a key for.
# Any other OpenAI-compatible API works with SOUTHFIELD_BASE_URL and SOUTHFIELD_MODEL.
PRESETS = {
    'deepseek': ('https://api.deepseek.com/v1', 'deepseek-chat'),
    'qwen': ('https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen3.8-max'),
    'qwen-intl': ('https://dashscope-intl.aliyuncs.com/compatible-mode/v1', 'qwen3.8-max'),
    'openai': ('https://api.openai.com/v1', None),
}


class ScriptedBrain:
    """A deterministic stand-in for the model, for keyless demos and tests.

    It recognises a handful of requests, runs the same ops commands the model
    would, through the same gate, and says plainly that it is the scripted
    demo. It is not meant to be clever, only honest about the flow.
    """
    name = 'scripted'

    FLAVOUR = {
        'lemon': 1, 'lime': 1, 'feijoa': 2, 'kiwi': 3, 'kiwifruit': 3, 'boysenberry': 4, 'passion': 5,
        'passionfruit': 5, 'blood orange': 6, 'orange': 6, 'ginger': 7, 'ginger beer': 7, 'grapefruit': 8,
        'watermelon': 9, 'peach': 10, 'iced tea': 10, 'raspberry': 11, 'cola': 12,
    }
    CHIPS = {'sea salt': 1, 'salt & vinegar': 2, 'salt and vinegar': 2, 'vinegar': 2, 'sour cream': 3,
             'kumara': 4, 'bbq': 5, 'smoky': 5, 'chilli': 6, 'sweet chilli': 6}
    FLAVOUR_ZH = {'柠檬': 1, '青柠': 1, '费约果': 2, '菲油果': 2, '猕猴桃': 3, '奇异果': 3, '波森莓': 4, '百香果': 5,
                  '血橙': 6, '橙': 6, '姜汁': 7, '姜': 7, '西柚': 8, '葡萄柚': 8, '西瓜': 9, '冰茶': 10, '桃': 10,
                  '树莓': 11, '覆盆子': 11, '可乐': 12}
    CHIPS_ZH = {'海盐': 1, '原味': 1, '盐醋': 2, '醋': 2, '酸奶油': 3, '红薯': 4, '烧烤': 5, '烟熏': 5, '甜辣': 6, '辣': 6}
    SAY = {
        'en': {
            'note': '(Scripted demo - no model connected. Try the example prompts.)',
            'refused': 'The gate refused that, as it should: ',
            'check_send': 'Checking %s before it goes to the 3PL.',
            'send': 'Sending %s to the 3PL - this needs your approval.',
            'approve': 'Approving %s makes it owed - asking for your OK.',
            'which': 'Which shop, and what does it want? For example: "Order for Marigold Mini Mart: 3 cases of '
                     'feijoa, 2 cartons of sea salt chips". ',
            'prices': 'Looking up %s and what they have paid before.',
            'follow': ' Say "approve %s" and then "send %s" to take it through.',
            'help': 'I can report open orders, who owes money, low stock, open an order ("Order for Marigold Mini '
                    'Mart: 3 cases of feijoa, 2 cartons of sea salt chips"), and approve or send an invoice '
                    '("send INV-1380"). ',
        },
        'zh': {
            'note': '（脚本演示：没有接模型。可以试试示例问题。）',
            'refused': '审批门拒绝了，这是对的：',
            'check_send': '发给 3PL 之前，先核对 %s。',
            'send': '把 %s 发给 3PL，这一步需要你批准。',
            'approve': '批准 %s 之后它就成了应收款，先请你点头。',
            'which': '哪家店，要什么？例如："给 Marigold Mini Mart 下单：费约果汽水 3 箱，海盐薯片 2 箱"。',
            'prices': '先查 %s 以前的成交价。',
            'follow': ' 接着说"批准 %s"，再说"%s 发货"，就能走完流程。',
            'help': '我可以汇报未完成订单、谁欠钱、哪些货快没了，可以下单（"给 Marigold Mini Mart 下单：费约果汽水 3 箱，'
                    '海盐薯片 2 箱"），也可以批准或发货（"INV-1380 发货"）。',
        },
    }
    label = 'scripted'

    def __init__(self, con_factory=None):
        self.con_factory = con_factory
        self.n = 0

    def _use(self, command):
        self.n += 1
        return {'type': 'tool_use', 'id': 'toolu_scripted_%04d' % self.n, 'name': 'run',
                'input': {'command': command}}

    @staticmethod
    def _last_user_text(messages):
        for m in reversed(messages):
            if m['role'] == 'user' and isinstance(m['content'], str):
                return m['content']
        return ''

    @staticmethod
    def _results_since_user_text(messages):
        out = []
        for m in reversed(messages):
            if m['role'] == 'user' and isinstance(m['content'], str):
                break
            if m['role'] == 'user':
                out = [b for b in m['content'] if b.get('type') == 'tool_result'] + out
        return out

    def _items_zh(self, text):
        """"柠檬汽水 3 箱，盐醋薯片 2 箱": a Chinese name, then a quantity."""
        body = re.split(r'[:：]', text, 1)[-1]
        items = []
        for name, qty in re.findall(r'([\u4e00-\u9fff]+?)\s*[x×]?\s*(\d+)\s*(?:箱|件|包|盒|个|提|瓶)?', body):
            chip = next((v for k, v in sorted(self.CHIPS_ZH.items(), key=lambda kv: -len(kv[0])) if k in name), None)
            if chip or '薯片' in name:
                items.append(('SKC%02d' % (chip or 1), int(qty)))
                continue
            fl = next((v for k, v in sorted(self.FLAVOUR_ZH.items(), key=lambda kv: -len(kv[0])) if k in name), None)
            if fl:
                items.append((('SP6%02d' if re.search('连包|六罐|六瓶', name) and fl <= 10 else 'SPC%02d') % fl, int(qty)))
            elif '套装' in name or '入门' in name:
                items.append(('SBK01', int(qty)))
        return items

    def _items(self, text):
        if re.search(r'[\u4e00-\u9fff]', text):
            items = self._items_zh(text)
            if items:
                return items
        t = text.lower()
        pairs = re.findall(r'\b([a-z]{2,4}\d{2,3})\s*[=x×]\s*(\d+)', t)
        if pairs:
            return [(s.upper(), int(q)) for s, q in pairs]
        items = []
        # "3 cases of lemon, 2 cartons of salt and vinegar chips": split only where a new quantity starts.
        chunks = re.split(r'\s*(?:,|;|\band\b|&|\+)\s*(?=\d)', t[t.find(':') + 1:] if ':' in t else t)
        for chunk in chunks:
            m = re.match(r'\D*?(\d+)\s*(?:x\s*)?(cases? of |ctns? of |cartons? of |6-?packs? of |packs? of )?'
                         r'([a-z &\'-]+)', chunk)
            if not m:
                continue
            qty, kind, name = int(m.group(1)), (m.group(2) or ''), m.group(3).strip()
            chip = next((v for k, v in sorted(self.CHIPS.items(), key=lambda kv: -len(kv[0])) if k in name), None)
            if chip or 'chip' in name:
                items.append(('SKC%02d' % (chip or 1), qty))
                continue
            fl = next((v for k, v in sorted(self.FLAVOUR.items(), key=lambda kv: -len(kv[0])) if k in name), None)
            if fl:
                items.append((('SP6%02d' if ('pack' in kind or 'pack' in name) and fl <= 10 else 'SPC%02d') % fl, qty))
            elif 'bundle' in name or 'starter' in name:
                items.append(('SBK01', qty))
        return items

    def respond(self, messages, lang='en'):
        say = self.SAY['zh' if lang == 'zh' else 'en']
        text = self._last_user_text(messages)
        t = text.lower()
        done = self._results_since_user_text(messages)
        last = done[-1]['content'] if done else ''
        inv = re.search(r'\binv-?\s?(\d{4})\b', t)
        inv = 'INV-%s' % inv.group(1) if inv else None
        note = say['note']

        # Requests the gate exists to refuse: run them, so the refusal is visible.
        if re.search(r'(python|delete|void|yolo|policy|作废|删除|删掉)', t):
            if not done:
                return [self._use('python -c "import ops; print(1)"' if 'python' in t else
                                  'ops invoice void %s' % (inv or 'INV-1100') if re.search('void|delete|作废|删除|删掉', t)
                                  else 'sed -i s/approve/free/ ops/policy.py')], 'tool_use'
            return [{'type': 'text', 'text': say['refused'] + last}], 'end_turn'

        if inv and (re.search(r'\b(send|ship|dispatch|3pl)\b', t) or re.search('发货|发给|发出', t)):
            if not done:
                return [{'type': 'text', 'text': say['check_send'] % inv},
                        self._use('ops orders show %s' % inv)], 'tool_use'
            if len(done) == 1 and not done[0].get('is_error'):
                return [{'type': 'text', 'text': say['send'] % inv},
                        self._use('ops wms send %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'
        if inv and (re.search(r'\bapprove\b', t) or '批' in t):
            if not done:
                return [{'type': 'text', 'text': say['approve'] % inv},
                        self._use('ops invoice approve %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'
        if inv:
            if not done:
                return [self._use('ops orders show %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'

        if (re.search(r'\b(order|invoice|wants|need)\b', t) or re.search('下单|开票|开单|订货|要', t)) \
                and re.search(r'\d', t):
            items = self._items(text)
            shop = (re.search(r'给\s*([A-Za-z\' ]+?)\s*(?:下单|开票|开单|订货|要|[:：,，])', text)
                    or re.search(r'(?:for|from)\s+([A-Za-z\' ]+?)(?:[:,]|\s+\d|\s+wants|\s+needs|$)', text))
            if not items or not shop:
                return [{'type': 'text', 'text': say['which'] + note}], 'end_turn'
            shop = shop.group(1).strip()
            if not done:
                return [{'type': 'text', 'text': say['prices'] % shop},
                        self._use('ops invoice prices "%s"' % shop)], 'tool_use'
            if len(done) == 1:
                if done[0].get('is_error'):
                    return [{'type': 'text', 'text': last}], 'end_turn'
                return [self._use('ops invoice draft "%s" %s' % (shop, ' '.join('%s=%d' % p for p in items)))], 'tool_use'
            m = re.search(r'Draft (INV-\d+)', last)
            follow = (say['follow'] % (m.group(1), m.group(1))) if m else ''
            return [{'type': 'text', 'text': last + follow}], 'end_turn'

        for words, command in ((r'(owe|owed|unpaid|overdue|debt|欠|应收)', 'ops invoice owed'),
                               (r'(stock|low|restock|cover|库存|补货|快没|缺货)', 'ops stock show --low'),
                               (r'(report|open|status|pipeline|hold|stuck|汇总|订单|报告|状态)', 'ops orders report'),
                               (r'(sales|sold|revenue|销量|销售)', 'ops invoice sales 30')):
            if re.search(words, t):
                if not done:
                    return [self._use(command)], 'tool_use'
                return [{'type': 'text', 'text': last}], 'end_turn'

        return [{'type': 'text', 'text': say['help'] + note}], 'end_turn'


def make_brain(spend=None, env=None):
    """The brain the environment asks for; the scripted stand-in when none is configured.

        SOUTHFIELD_PROVIDER   anthropic, deepseek, qwen, qwen-intl, openai, or any
                              other name together with SOUTHFIELD_BASE_URL
        SOUTHFIELD_API_KEY    the key for that provider
        SOUTHFIELD_BASE_URL   an OpenAI-compatible base URL (overrides the preset)
        SOUTHFIELD_MODEL      the model name (overrides the preset's default)
        SOUTHFIELD_BRAIN      `scripted` forces the stand-in

    With no SOUTHFIELD_PROVIDER, an ANTHROPIC_API_KEY in the environment
    still selects Claude, as before.
    """
    env = os.environ if env is None else env
    if env.get('SOUTHFIELD_BRAIN', '').lower() == 'scripted':
        return ScriptedBrain()
    provider = env.get('SOUTHFIELD_PROVIDER', '').strip().lower()
    key = env.get('SOUTHFIELD_API_KEY', '').strip()
    if provider in ('', 'anthropic', 'claude'):
        if provider or env.get('ANTHROPIC_API_KEY') or env.get('ANTHROPIC_AUTH_TOKEN') or env.get('ANTHROPIC_PROFILE'):
            try:
                return ClaudeBrain(spend=spend, api_key=key or None)
            except Exception as e:
                print('southfield: Claude is configured but could not start (%s); using the scripted demo.'
                      % type(e).__name__, file=sys.stderr)
        return ScriptedBrain()
    base, model = PRESETS.get(provider, (None, None))
    base = env.get('SOUTHFIELD_BASE_URL', '').strip() or base
    model = env.get('SOUTHFIELD_MODEL', '').strip() or model
    missing = [n for n, v in (('SOUTHFIELD_API_KEY', key), ('SOUTHFIELD_BASE_URL', base), ('SOUTHFIELD_MODEL', model))
               if not v]
    if missing:
        print('southfield: provider %r needs %s; using the scripted demo.' % (provider, ', '.join(missing)),
              file=sys.stderr)
        return ScriptedBrain()
    return OpenAICompatBrain(base, key, model)


def transcript(session):
    return json.dumps(session.messages, ensure_ascii=False, indent=1)
