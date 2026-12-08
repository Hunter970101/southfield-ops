# Southfield Ops

An LLM operations agent for a wholesale distributor: it takes orders from a team
chat, drafts invoices, sends dispatches to a third-party warehouse, keeps the
stock ledger and chases what is unpaid. A person presses a button for anything
that moves goods or money.

This is the public edition of a system that runs in production for a New
Zealand wholesaler. The business, its customers and its data are replaced here
by **Southfield Supply Co.**, a fictional drinks and snacks wholesaler; the code,
the rules and the lessons are the real ones.

> Work in progress. Done so far: synthetic data, sandbox database, the approval
> gate with its tests, the sensitive-data scan. Next: the ops tools with mock
> accounting and warehouse adapters, the dashboard, and the agent chat inside it.

## What is in here

| Path | What it is |
|---|---|
| `ops/policy.py` | The approval gate. Every command the agent wants to run is classified as read / free / approve / block before it runs. Pure, tested, shared by the chat bot and the web demo. |
| `ops/db.py` | The sandbox database. Each demo visitor gets a private copy. |
| `data/generate.py` | Deterministic generator for the demo data. Real NZ suburbs; every shop, person, price and amount invented. |
| `scripts/check_sensitive.py` | Fails the build if anything resembling the real business gets in: emails, phone numbers, keys, or any name on a private denylist. |
| `docs/decisions/` | Why the system works the way it does: each change traced to the problem in production that caused it. |

## Run it

```bash
python -m venv .venv && .venv/Scripts/activate      # or: source .venv/bin/activate
pip install -r requirements-dev.txt
python data/generate.py                             # regenerate data/seed (already committed)
python -m ops.db build var/demo.db
python -m pytest -q
python scripts/check_sensitive.py
```

## About the data

No record here was derived from a real one - not renamed, not perturbed. A
perturbed coordinate plus an order history is enough to recognise a real shop,
so the generator only borrows the *shape* of the real network: around 110
stores, seven in ten in Auckland, four kinds of payer (prepaid, occasionally
late, chronically late, consignment), and a pipeline with holds and stuck
orders in it. Phone numbers are not dialable and emails are `@example.com`.

## License

MIT
