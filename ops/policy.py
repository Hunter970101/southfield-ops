"""
The approval gate: what the agent may run on its own, what needs a person to
press a button, and what it may not run at all.

The agent works by running commands, the same way a person at a terminal
would. Every command passes through `classify` before it runs and lands in one
of four tiers:

    read     runs; nothing changes
    free     runs without a button, and is announced afterwards. Writes that a
             later human step undoes or checks anyway (a DRAFT invoice still
             has to be approved), or that only record and annotate.
    approve  runs only after a person presses Allow - every time. The button
             shows the exact command, so the approver reads what will run.
    block    refused, with a message telling the agent the road that works.

This module is pure: no I/O beyond reading a spec file for its summary, no
framework. The production bot wires it into its chat gateway's pre-tool hook;
the web demo calls it from its own agent loop. One rule set, two channels.

How the tiers came about is in docs/decisions/. In short: everything started
behind a button, the buttons came so often people stopped reading them, and
the low-risk writes were moved to `free` (2026-12-02). The blocks each exist
because the agent once tried exactly that.
"""
import json
import os
import re
from dataclasses import dataclass

READ, FREE, APPROVE, BLOCK = 'read', 'free', 'approve', 'block'


@dataclass(frozen=True)
class Decision:
    tier: str
    reason: str = ''
    summary: str = ''   # what the approver is saying yes to (approve tier only)

    @property
    def runs_without_asking(self):
        return self.tier in (READ, FREE)


# -------------------------------------------------------------------------
# Command grammar: `ops <tool> <verb> ...` (or `python -m ops ...`).
# For each tool: the verbs that only read, the writes that need no button,
# and the writes that do. A verb on no list is treated as a write that needs
# a button - an unknown verb is never assumed safe.
# -------------------------------------------------------------------------
TOOLS = {
    'orders': {
        'read': {'list', 'show', 'find', 'report', 'help'},
        'free': {'new', 'link', 'hold', 'unhold', 'note', 'next', 'method', 'alias', 'shipped', 'delivered',
                 'sync'},
        'approve': {'cancel'},
    },
    'invoice': {
        'read': {'match', 'contacts', 'items', 'status', 'history', 'owed', 'sales', 'prices', 'help'},
        # A draft still has to be approved by a person in the accounting system.
        'free': {'draft', 'phone', 'street', 'rename'},
        # Changing an issued invoice changes what the customer owes.
        'approve': {'approve', 'qty', 'price', 'due', 'add', 'swap'},
        # Never, from the agent: these lose history a person may need.
        'block': {'void', 'delete'},
    },
    'wms': {  # the 3PL warehouse
        'read': {'status', 'stock', 'track', 'help'},
        'free': {'note'},
        'approve': {'send'},   # goods leave the building
        'block': {'cancel'},
    },
    'stock': {
        'read': {'show', 'find', 'help'},
        'free': {'post'},      # a ledger entry for a dispatch the 3PL already confirmed
        'approve': {'adjust'},
    },
    # The general-purpose write for anything no command covers. Its card shows
    # the exact request.
    'api': {'read': {'help'}, 'approve': {'write'}},
    'auth': {'read': {'status'}, 'approve': {'login'}},
}

# Shell chaining outside quotes. One command per approval, or the approver
# cannot see what they are approving. `contacts "A & J Store"` is one command.
_CHAIN = re.compile(r'[;&|`\n]|\$\(|[<>]')
_QUOTED = re.compile(r"'[^']*'|\"[^\"$`]*\"")

_OPS = re.compile(r'^\s*(?:python3?(?:\.\d+)?\s+-m\s+)?ops\s+(\S+)(?:\s+(\S+))?(.*)$', re.S)
_READONLY = re.compile(r'^\s*(?:python3?(?:\.\d+)?\s+-m\s+)?ops\s+readonly\s+(\S+\.py)\s*$')
_PYTHON = re.compile(r'(^|[\s/(])(python3?(\.\d+)?|py)(\s|$)')
_EDIT_CODE = re.compile(r'(\bsed\s+-\S*i|\btee\b|\bcp\b|\bmv\b|\brm\b|\bchmod\b|\btouch\b|>)[^;&|]*\bops/')
_SELF_CONFIG = re.compile(r'\bpolicy\.py\b|\bapprovals?\.(mode|yaml)\b|/yolo\b|\bhermes\b.*\b(config|plugins)\b')

READONLY_HINT = ('For a question no command answers, write a query script and run it with '
                 '`ops readonly <script.py>`: every write is cut at the network layer, no approval needed. '
                 'For a write no command covers, use `ops api write <spec.json>`, which asks for approval.')


def chained(command):
    return bool(_CHAIN.search(_QUOTED.sub('""', command or '')))


def classify(command, bypass_active=False, root=None):
    """Decide what happens to one command the agent wants to run.

    `bypass_active` is True when the host's approval prompts are switched off
    (a "yolo" mode). The gate would then wave everything through, so every
    approve-tier command is blocked outright instead: no approvals means no
    writes, never writes without approvals.
    """
    c = (command or '').strip()
    low = c.lower()
    if not c:
        return Decision(BLOCK, 'Empty command.')

    # The agent may not loosen its own rules or rewrite its own tools.
    if _SELF_CONFIG.search(low):
        return Decision(BLOCK, 'The agent cannot change its own approval rules or configuration.')
    if _EDIT_CODE.search(low):
        return Decision(BLOCK, 'The agent cannot edit the ops tools; code is deployed by a person.')

    if _READONLY.match(c):
        return Decision(READ, 'Query script under the read-only runner.')

    m = _OPS.match(c)
    if not m:
        if _PYTHON.search(low):
            # python -c, a script run directly, stdin: any of these could reach
            # the accounting API with no gate in front of it.
            return Decision(BLOCK, 'Python runs only as an ops command. ' + READONLY_HINT)
        return Decision(BLOCK, 'Only ops commands run here. ' + READONLY_HINT)

    tool, verb, rest = m.group(1).lower(), (m.group(2) or 'help').lower(), m.group(3) or ''
    spec = TOOLS.get(tool)
    if spec is None:
        return Decision(BLOCK, 'Unknown tool "%s". Tools: %s.' % (tool, ', '.join(sorted(TOOLS))))

    if chained(c):
        if verb in spec.get('read', ()) and not any(verb in spec.get(k, ()) for k in ('free', 'approve')):
            return Decision(BLOCK, 'Run one command at a time: no ; && | or redirects.')
        return Decision(BLOCK, '`ops %s %s` must run on its own - no ; && | or redirects - so the person '
                               'approving can see exactly what runs.' % (tool, verb))

    if verb in spec.get('block', ()):
        return Decision(BLOCK, '`ops %s %s` is never run by the agent. Ask a person to do it.' % (tool, verb))
    if verb in spec.get('read', ()):
        return Decision(READ)

    # `--dry` prints what a write would do and writes nothing - unless it is
    # smuggled next to a flag that does the real thing.
    if re.search(r'\s--dry(\s|$)', rest) and '--send' not in rest:
        return Decision(READ, 'Dry run.')

    if verb in spec.get('free', ()):
        return Decision(FREE, 'Low-risk write: runs now, announced afterwards.')

    if tool == 'api' and verb == 'write':
        note = _note_on_3pl_order(rest, root)
        if note:
            return Decision(FREE, 'A note on a 3PL order.')

    if bypass_active:
        return Decision(BLOCK, 'Approvals are switched off, so writes that need one are refused. '
                               'Turn approvals back on first.')
    why = 'Needs approval: `ops %s %s`.' % (tool, verb)
    if verb not in spec.get('approve', ()):
        why = 'Unrecognised write `ops %s %s`, so it needs approval.' % (tool, verb)
    return Decision(APPROVE, why, summary=summarise(c, root))


def _spec_path(rest, root):
    m = re.search(r'(\S+\.json)', rest)
    if not m:
        return None
    p = m.group(1).strip('\'"')
    return p if os.path.isabs(p) else os.path.join(root or os.getcwd(), p)


def _note_on_3pl_order(rest, root):
    path = _spec_path(rest, root)
    try:
        with open(path, encoding='utf-8') as f:
            s = json.load(f)
    except Exception:
        return False
    return (s.get('service') == 'wms' and str(s.get('method')).upper() == 'POST'
            and bool(re.fullmatch(r'/consignments/[A-Za-z0-9-]{4,}/notes/?', str(s.get('path') or ''))))


def summarise(command, root=None):
    """What the approval card shows: the spec's contents, not just a file name."""
    path = _spec_path(command, root)
    if not path:
        return command.strip()[:300]
    try:
        with open(path, encoding='utf-8') as f:
            s = json.load(f)
    except Exception:
        return '%s\n(cannot read %s)' % (command.strip()[:300], os.path.basename(path))
    if 'service' in s:  # an api write
        body = json.dumps(s.get('body'), ensure_ascii=False)
        return '%s\n%s %s %s\n%s' % (s.get('summary', '(no summary given)'), s.get('service'), s.get('method'),
                                     s.get('path'), body[:1500])
    lines = s.get('lines') or []
    items = ', '.join('%s x%g%s' % (l.get('sku'), l.get('qty') or 0,
                                    ' @$%.2f' % l['unit'] if l.get('unit') is not None else '') for l in lines)
    out = '%s | %s\n%s (%g units)' % (s.get('invoice') or s.get('ref') or os.path.basename(path),
                                      s.get('customer', ''), items, sum(l.get('qty') or 0 for l in lines))
    if s.get('pickup'):
        out += '\nPICKUP by %s' % s['pickup']
    elif s.get('street'):
        out += '\nDeliver to: %s' % ', '.join(str(s[k]) for k in ('street', 'suburb', 'city', 'postcode') if s.get(k))
    return out
