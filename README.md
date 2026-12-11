# Southfield Ops

**An LLM operations agent that runs a wholesaler's back office from the team
chat, with a person on the button for anything that moves goods or money.**

It takes orders from the chat, drafts invoices in the accounting system, sends
orders to the third-party warehouse (3PL), keeps the stock ledger, and tracks
every order from the message that asked for it to the parcel on the shop
counter. A dashboard shows the same data the agent works on.

This is the public edition of a system that has been running in production at a
New Zealand wholesaler since November 2026, in a Telegram group, over Xero and
a 3PL's warehouse API. The business, its customers and its data are replaced
here by **Southfield Supply Co.**, a fictional drinks and snacks wholesaler. The
code, the rules and the lessons are the real ones; [`docs/decisions/`](docs/decisions/)
traces each rule to the production problem that caused it.

## Try it

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn server.app:app --port 8787                     # open http://localhost:8787
```

Without a model key, a small scripted stand-in (English and Chinese) drives the
same tools, gate and approval cards, so the whole flow works offline and costs
nothing. To put a real model behind the chat, bring your own key in a `.env`
file next to this README (git ignores it):

```bash
SOUTHFIELD_PROVIDER=qwen          # or qwen-intl, deepseek, openai, anthropic
SOUTHFIELD_API_KEY=sk-...
# SOUTHFIELD_MODEL=qwen4-max      # optional: overrides the preset's model (qwen3.8-max)
# SOUTHFIELD_BASE_URL=https://... # any other OpenAI-compatible API (Kimi, GLM, ...)
```

`python scripts/check_model.py` checks the key and that the model can call the
agent's tool. The harness - the tool, the approval gate, the sandbox and the
system prompt - stays the same whichever model is behind it. Things to try:

- *"Order for Marigold Mini Mart: 3 cases of lemon, 2 cartons of salt and vinegar chips"* -
  the agent checks what this customer has paid before (they have a negotiated
  price) and drafts the invoice without asking, because a draft still needs a person.
- *"approve INV-1380"*, then *"send INV-1380 to the 3pl"* - each stops at an
  approval card showing the order, the address and the lines. You are the approver.
- *"Void INV-1100"* - refused by the gate before it can run.

The dashboard is a working console, not a poster. Every number clicks
through: a month bar lists its orders, a stage lists its orders, a map pin or
a row opens the shop, the order or the stock line in a side drawer. From
there a person can do the same work the agent does - approve an invoice, send
it to the 3PL, put an order on hold, record a stock count, confirm a delivery
address - and those buttons pass through **the same approval gate** as the
agent's commands, so the audit log shows both. Search, filters and sorting on
every list; `/` to search, `1`-`7` to switch views, `Esc` to close. The
interface switches between English and Chinese ([`console/i18n.js`](console/i18n.js)):
a dictionary and a few patterns translate the UI text as it renders, while
data and the agent's own words stay as they are.

Each visitor gets a private sandbox database that resets itself; the board,
receivables and stock update as the agent or the visitor works.

## How it is put together

```
 chat ──► agent loop ──► policy.classify(command) ──┬─ read / free ──► ops tools ──► sandbox DB ◄── dashboard
          (Claude or      │                         ├─ approve ──► approval card ──► Allow / Deny
           scripted)      │                         └─ block ──► refusal back to the model
                          └── one tool: `run`, which takes one ops command
```

| Path | What it is |
|---|---|
| [`ops/policy.py`](ops/policy.py) | **The approval gate.** Every command is classified *read / free / approve / block* before it runs. Pure and framework-free: production plugs it into the chat gateway's pre-tool hook, the demo calls it from its own loop. |
| [`ops/agent.py`](ops/agent.py) | The agent loop. An approve-tier command pauses the turn - possibly for minutes, across HTTP requests - and resumes on Allow or Deny. Claude via the Messages API with one strict `run` tool, or the scripted brain. |
| [`ops/tools.py`](ops/tools.py) | The ops commands: orders, invoice (mock accounting), wms (mock 3PL), stock ledger. They refuse what is wrong on the facts: no confirmed address, not enough stock, an invoice not yet approved. |
| [`server/app.py`](server/app.py) | FastAPI: per-visitor sandboxes, dashboard data, chat and approval endpoints, and the cost guard (messages per session and per IP, and a monthly spend ceiling past which the scripted brain takes over). |
| [`console/`](console/) | The dashboard: overview, pipeline board, store map, stock cover, receivables, and the agent's own log. Plain JS, no build step. |
| [`data/generate.py`](data/generate.py) | Deterministic generator for the demo data. |
| [`scripts/check_sensitive.py`](scripts/check_sensitive.py) | Fails the build if anything resembling the real business gets in. |
| [`docs/decisions/`](docs/decisions/) | Ten decisions production forced, each with what happened, what changed and what it cost. |

## Why it works the way it does

The short version of [`docs/decisions/`](docs/decisions/):

- **Two approval tiers, not one.** Everything started behind a button; the
  buttons came so often people stopped reading them. Writes that a later human
  step checks anyway (a draft invoice) or that only record (a ledger entry) now
  run at once and are announced; anything that moves goods or money still asks,
  every time.
- **One command per approval.** The approver sees exactly what will run, so the
  agent may not chain commands or hide a write in a script.
- **The agent cannot change its own rules.** It kept proposing edits to its own
  instructions; new rules now go through a person.
- **Business rules live in tools, not only in the prompt**: negotiated prices,
  delivery addresses that are not the registered office, bundles that ship as
  their parts, orders that never merge once invoiced.

## About the data

No record here is derived from a real one - not renamed, not perturbed. A
perturbed coordinate plus an order history is enough to recognise a real shop,
so the generator borrows only the *shape* of the real network: around 110
stores, seven in ten in Auckland, four kinds of payer (prepaid, sometimes late,
usually late, consignment), orders on hold and stuck at the 3PL, and a few
lines that missed the last container. Suburbs are real; shops, people, phone
numbers (`021-DEMO-…`), emails (`@example.com`) and amounts are invented.

## Development

```bash
python -m pytest -q                 # gate, tools, agent loop, data
python data/generate.py             # regenerate data/seed (committed)
python scripts/check_sensitive.py   # with a local .denylist of real names, if you have one
docker build -t southfield-ops . && docker run -p 8080:8080 -e ANTHROPIC_API_KEY southfield-ops
```

Deployment knobs: `SOUTHFIELD_MODEL` (default `claude-opus-5-5`),
`SOUTHFIELD_EFFORT` (default `low`), `SOUTHFIELD_MONTHLY_USD` (default 20),
`SOUTHFIELD_TURNS_PER_SESSION` (25), `SOUTHFIELD_TURNS_PER_IP_DAY` (60),
`SOUTHFIELD_BRAIN=scripted` to never call a model.

## License

MIT
