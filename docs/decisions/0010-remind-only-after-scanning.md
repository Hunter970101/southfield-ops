# 0010. Remind only after scanning

## Context

Before the chat agent existed, the owner worked the order pipeline with an
assistant that kept a to-do list between sessions: invoices to chase, stock
transfers to book, dispatches to confirm. In October 2026 that list caused its
own problem. The assistant kept reminding the owner of things they had already
done, because the list was only updated when someone remembered to update it.

On 20 October the owner said it plainly: when the warehouse has shipped
something, just book it; scan my email before telling me what is left; stop
reminding me of work I have finished. Five days later the assistant listed
to-dos from memory again, in passing, at the end of an unrelated answer, and
most of them were already done.

## Decision

- No reminder without a scan. Before listing anything as outstanding, check the
  sources that would show it is finished: recent email, and the 3PL's status
  for every order waiting to ship. Anything already done is dropped, not
  mentioned.
- A passing mention counts as a reminder. If there has been no scan, list
  nothing and offer to scan instead.
- When the 3PL reports a dispatch, book it into the stock ledger straight away
  at the quantities actually shipped. Do not ask first.
- Anything the scan reveals that the ledger has not recorded (a collection, a
  transfer, a delivery in) is added to the list.
- Long term, derive the list from data instead of keeping one. That is what the
  orders table (0008) eventually did: its report is computed from the
  accounting system and the WMS each time, so it cannot go stale the way a
  hand-kept list does.

## Consequences / trade-offs

- A reminder costs a few reads first, so it is slower to produce.
- Booking dispatches without asking means the ledger follows the 3PL's record.
  If the 3PL has it wrong, the ledger is wrong too; the monthly stocktake is
  where that gets caught.
- Reminders became rarer and more trusted, which matters more than how quickly
  they arrive.

## Where it lives

- `ops/tools.py`: `orders_report()` builds the open-order list, holds, stuck
  consignments and overdue balance from the database every time it runs;
  `stock_post()` books the movements for an order the 3PL has dispatched and
  refuses one it has not.
- `ops/policy.py`: `stock post` is in the `free` tier, so booking a confirmed
  dispatch needs no button; `orders report` is a read.
