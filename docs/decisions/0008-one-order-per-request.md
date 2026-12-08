# 0008. One order per request, fixed once invoiced

## Context

Until December 2026 there was no order record. An order's state was spread
across the accounting system (the invoice), the 3PL's WMS (the consignment and
its notes), email, a holds file of free-text notes, and the group chat. People
and the agent both read it wrong.

The incident that forced the change: on 7 December a dispatch was voided at the
3PL, and the owner only found out later, having believed for days that the
order had gone out long before. Nothing anywhere said "this order is not on its
way".

Two habits made it worse. Short-stock leftovers were spun off as suffixed
invoices (INV-1204B) and sometimes merged into the shop's next order, so one
request's goods could end up on another request's invoice. And "on hold" was
treated as a gate: an order waiting for a phone number or a receiver's name sat
still, even though nothing stopped it being sent.

## Decision

A structured orders table went live on 9 December 2026, replacing the holds
file:

- **One order = one request** from a customer (O1209-01). Its invoices and 3PL
  consignments hang under it. An order is fixed once invoiced: a new request
  from the same shop is always a new order, never merged into an old one.
- **Done means delivered.** States run received, invoiced, at 3PL, part
  shipped, shipped, delivered (or cancelled). They are worked out by syncing
  with the accounting system and the WMS, not typed in, so a voided or stuck
  consignment shows up as a problem rather than a stale "sent". Staff pickups
  count as delivered two days after the 3PL hands them over.
- **Waiting for stock is not a state.** It is derived from what the 3PL can
  cover, and listed separately in the report.
- **A hold is a flag, not a gate.** It exists so nothing is forgotten. Send
  what can be sent and chase missing details in parallel. Only real blockers
  stop a dispatch: no delivery address, no stock, or someone said wait.
- **Find it the way people ask.** Staff look orders up by invoice number, so
  invoice number, order id, consignment number and the team's nicknames for
  shops all find the same order, and every message leads with the invoice
  number. A report goes to the group twice a day.

## Consequences / trade-offs

- Orders open since 25 November (43 of them) were migrated in on day one.
- Backorders are slightly more work: a short invoice is either reduced and the
  rest invoiced separately, or carried onto the shop's next invoice while both
  orders stay separate records.
- The table is server state, so it is backed up daily.

## Where it lives

- `ops/db.py`: `STATES`, the `orders` table with `hold`, `stuck`, `invoice`,
  `consignment`.
- `ops/tools.py`: `inv_draft()` refuses to re-invoice an order ("a new request
  is a new order"); `wms_send()` stops only for `address` or `manual` holds and
  clears a `stock` hold when it sends; `orders_report()` and `orders_show()`.
- `ops/policy.py`: order bookkeeping verbs are `free`; `orders cancel` needs
  approval.
