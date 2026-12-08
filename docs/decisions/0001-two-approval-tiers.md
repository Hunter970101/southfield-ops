# 0001. Two approval tiers instead of one

## Context

The agent went live in the team's Telegram group on 25 November 2026 with a
single rule: every command that wrote anything waited for a person to press
Allow. That covered drafting an invoice, fixing a phone number on a contact,
booking a dispatch into the stock ledger, and sending goods out of the
warehouse, all with the same button.

Within a week the buttons came so often that people stopped reading them. A
typical order produced several cards in a row (draft, contact fix, ledger post,
3PL note), most of them for steps that a later human step would check anyway.
Approvers learned to tap Allow on reflex, which is the one habit an approval
gate must not teach: the card that matters (goods leaving the building) looked
exactly like the ten that did not.

## Decision

On 2 December 2026 the owner split writes into two tiers:

- **free**: runs without a button and is announced in the chat afterwards.
  Only writes that a later human step undoes or checks, or that only record
  and annotate: a DRAFT invoice (it still has to be approved in Xero), contact
  edits, order holds and notes, a ledger post for a dispatch the 3PL has
  already confirmed, a note on a 3PL order.
- **approve**: a button every time. Sending a dispatch to the 3PL, approving an
  invoice, changing an invoice already issued (quantity, price, due date, added
  or swapped lines), any general-purpose API write, re-authorising a connection.

Two rules keep the gate fail-closed. A verb the policy does not recognise is
treated as needing approval, never as safe. And each approval covers exactly
one call: the chat platform's "Session" and "Always" buttons are neutralised by
giving every call a fresh rule key, so the next write asks again.

## Consequences / trade-offs

- Far fewer cards, and the ones left are the ones that move goods or money, so
  they get read.
- A wrong draft or a wrong contact edit can now happen without anyone pressing
  anything. That risk was accepted because the draft still stops at the human
  approval in Xero, and every free write is announced in the group.
- The free list is a judgement call that has to be revisited whenever a new
  write is added. The default for a new verb is "approve".

## Where it lives

- `ops/policy.py`: the `TOOLS` table (`read` / `free` / `approve` / `block` per
  verb) and `classify()`, which returns `APPROVE` for any unlisted verb.
- `tests/test_policy.py`: `test_low_risk_writes_need_no_button` and
  `test_writes_that_matter_need_approval` (which includes an unknown verb).
