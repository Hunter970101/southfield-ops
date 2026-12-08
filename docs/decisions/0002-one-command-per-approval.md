# 0002. One command per approval, and the card shows what it approves

## Context

The approval card shows the command the agent wants to run. The first live
week (late November 2026) showed that this is only as good as what the card
actually displays.

First, one shell line can carry several commands. `approve INV-1212 && send
INV-1212`, or a write tucked behind `;`, `|` or `$(...)`, puts a second action
on the same card. The approver reads the first part, presses Allow, and has
authorised something they never looked at.

Second, the first real write produced a card that carried only a file path:
the dispatch spec was a JSON file, so the approver saw `send spec.json` and
nothing about the customer, the quantities or the delivery address.

A third problem came from the fix for the first one: the guard took the `&` in
a contact search like `contacts "A & J Store"` for chaining and blocked a
harmless lookup.

## Decision

- A write must be a single command. Chaining operators, pipes, command
  substitution and redirects are refused outright for writes, and for reads
  too, so the agent learns one habit. The refusal tells the agent to run the
  commands one at a time.
- Text inside quotes is ignored when looking for chaining, so a shop name with
  an ampersand is one command.
- The card shows the contents of the spec, not its file name: invoice,
  customer, each SKU with quantity and price, the unit total, and the delivery
  address or "PICKUP by ...". A general-purpose API write shows its stated
  summary, the method and path, and the request body.
- The agent's instructions say: before running a write, post one message
  saying what it is about to do (customer, invoice, lines, amount, address). If
  a person presses Deny or the button times out, stop and ask; do not try the
  same thing another way.

## Consequences / trade-offs

- A two-step job (approve, then send) costs two cards. That is the point: they
  are two decisions.
- The quote-stripping rule is a small parser, and parsers have edge cases. It
  treats only balanced quotes without `$` or backticks as inert, and errs
  towards blocking.

## Where it lives

- `ops/policy.py`: `chained()` with `_CHAIN` and `_QUOTED`; the chained branch
  of `classify()`; `summarise()` builds the card text from the spec.
- `tests/test_policy.py`: the chaining cases in `test_blocked`, the quoted `&`
  case in `test_reads_run`, and `test_approval_card_reads_the_order_spec`.
