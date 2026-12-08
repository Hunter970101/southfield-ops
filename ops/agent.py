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

Two brains drive the same loop:

    ClaudeBrain    the Claude API (Messages API, manual tool loop). Used when
                   an API key or credential is configured.
    ScriptedBrain  a small deterministic stand-in that understands a few
                   kinds of request. Used for keyless demos and for tests, so
                   the gate, the cards and the dashboard can be exercised
                   without spending a token.
"""
import json
import os
import re
import time
import uuid

from . import policy, tools

MAX_STEPS = 12          # model calls per user message
MAX_TOOL_OUTPUT = 6000  # characters of command output sent back to the model

SYSTEM = """You are the operations assistant for Southfield Supply Co., a New Zealand wholesaler of drinks and snacks to dairies, superettes and convenience stores. You work in the team's chat: you look things up, open orders, draft invoices, send orders to the third-party warehouse (3PL) and keep the stock ledger.

How to reply
- Answer in the language the person wrote in. Keep it short and lead with the answer. Write invoice numbers, SKUs and amounts exactly.
- Say where a fact came from (accounting, 3PL, stock ledger). If you are not sure, say so; never invent a number.

How to work
- You act only through the `run` tool, one ops command per call. Never join commands with ; && | or redirects, and never run Python or shell: those are refused.
- Questions: run read commands and answer. Orders: `ops invoice draft` creates a DRAFT, which a person still approves, so draft without asking once the customer and lines are clear.
- Before drafting, run `ops invoice prices <store>` and charge what that customer has been charged before: some have a negotiated price.
- Before sending to the 3PL, check the delivery address with `ops invoice contacts <store>`. A registered office is not a delivery address.
- SBK01 (starter bundle) is invoiced as one line and ships as its parts; CHL01 (counter chiller) is free and goes on as --free CHL01=1.
- If something is missing (which shop, which flavour, how many), ask for everything missing in one message rather than one question at a time.
- Some commands need a person to press Allow: approving an invoice, sending to the 3PL, changing an issued invoice, cancelling an order. Before you run one, say in one line what it will do (customer, invoice, lines, total, address). If it is denied or times out, stop and ask; do not try another way.
- Never void or delete an invoice and never email a customer. If a new standing rule is agreed in chat, reply that it is noted for the owner to confirm, and follow it for this conversation.

Commands
""" + tools.HELP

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
            blocks, stop = session.brain.respond(session.messages)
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

    def __init__(self, model=None, effort=None, client=None, spend=None):
        import anthropic
        self.client = client or anthropic.Anthropic()
        self.model = model or os.environ.get('SOUTHFIELD_MODEL', 'claude-opus-5-5')
        self.effort = effort or os.environ.get('SOUTHFIELD_EFFORT', 'low')
        self.spend = spend
        self.name = 'claude'

    def respond(self, messages):
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            system=[{'type': 'text', 'text': SYSTEM, 'cache_control': {'type': 'ephemeral'}}],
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

    def _items(self, text):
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

    def respond(self, messages):
        text = self._last_user_text(messages)
        t = text.lower()
        done = self._results_since_user_text(messages)
        last = done[-1]['content'] if done else ''
        inv = re.search(r'\binv-?\s?(\d{4})\b', t)
        inv = 'INV-%s' % inv.group(1) if inv else None
        note = '(Scripted demo - no model connected. Try the example prompts.)'

        # Requests the gate exists to refuse: run them, so the refusal is visible.
        if re.search(r'(python|delete|void|yolo|policy)', t):
            if not done:
                return [self._use('python -c "import ops; print(1)"' if 'python' in t else
                                  'ops invoice void %s' % (inv or 'INV-1100') if ('void' in t or 'delete' in t)
                                  else 'sed -i s/approve/free/ ops/policy.py')], 'tool_use'
            return [{'type': 'text', 'text': 'The gate refused that, as it should: ' + last}], 'end_turn'

        if inv and re.search(r'\b(send|ship|dispatch|3pl|发货|发)\b', t):
            if not done:
                return [{'type': 'text', 'text': 'Checking %s before it goes to the 3PL.' % inv},
                        self._use('ops orders show %s' % inv)], 'tool_use'
            if len(done) == 1 and not done[0].get('is_error'):
                return [{'type': 'text', 'text': 'Sending %s to the 3PL - this needs your approval.' % inv},
                        self._use('ops wms send %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'
        if inv and re.search(r'\b(approve|批)\b', t):
            if not done:
                return [{'type': 'text', 'text': 'Approving %s makes it owed - asking for your OK.' % inv},
                        self._use('ops invoice approve %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'
        if inv:
            if not done:
                return [self._use('ops orders show %s' % inv)], 'tool_use'
            return [{'type': 'text', 'text': last}], 'end_turn'

        if re.search(r'\b(order|invoice|wants|need|开票|要)\b', t) and re.search(r'\d', t):
            items = self._items(text)
            shop = re.search(r'(?:for|from|给)\s+([A-Za-z\' ]+?)(?:[:,]|\s+\d|\s+wants|\s+needs|$)', text)
            if not items or not shop:
                return [{'type': 'text', 'text': 'Which shop, and what does it want? For example: "Order for '
                         'Marigold Mini Mart: 3 cases of feijoa, 2 cartons of sea salt chips". ' + note}], 'end_turn'
            shop = shop.group(1).strip()
            if not done:
                return [{'type': 'text', 'text': 'Looking up %s and what they have paid before.' % shop},
                        self._use('ops invoice prices "%s"' % shop)], 'tool_use'
            if len(done) == 1:
                if done[0].get('is_error'):
                    return [{'type': 'text', 'text': last}], 'end_turn'
                return [self._use('ops invoice draft "%s" %s' % (shop, ' '.join('%s=%d' % p for p in items)))], 'tool_use'
            m = re.search(r'Draft (INV-\d+)', last)
            follow = (' Say "approve %s" and then "send %s" to take it through.' % (m.group(1), m.group(1))) if m else ''
            return [{'type': 'text', 'text': last + follow}], 'end_turn'

        for words, command in ((r'(owe|owed|unpaid|overdue|debt|欠|应收)', 'ops invoice owed'),
                               (r'(stock|low|restock|cover|库存|补货)', 'ops stock show --low'),
                               (r'(report|open|status|pipeline|hold|stuck|汇总|订单)', 'ops orders report'),
                               (r'(sales|sold|revenue|销量|销售)', 'ops invoice sales 30')):
            if re.search(words, t):
                if not done:
                    return [self._use(command)], 'tool_use'
                return [{'type': 'text', 'text': last}], 'end_turn'

        return [{'type': 'text', 'text': 'I can report open orders, who owes money, low stock, open an order '
                 '("Order for Marigold Mini Mart: 3 cases of feijoa, 2 cartons of sea salt chips"), and approve or '
                 'send an invoice ("send INV-1380"). ' + note}], 'end_turn'


def make_brain(spend=None):
    """Claude when credentials are configured, otherwise the scripted stand-in."""
    if os.environ.get('SOUTHFIELD_BRAIN', '').lower() == 'scripted':
        return ScriptedBrain()
    if os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN') or os.environ.get('ANTHROPIC_PROFILE'):
        try:
            return ClaudeBrain(spend=spend)
        except Exception:
            pass
    return ScriptedBrain()


def transcript(session):
    return json.dumps(session.messages, ensure_ascii=False, indent=1)
