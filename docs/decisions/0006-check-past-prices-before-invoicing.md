# 0006. Check past prices before invoicing

## Context

Most customers pay list price. Some do not: a long-standing shop may have a
negotiated unit price, a few have a discount that used to sit on the invoice
as a separate line, and some get an item free under an agreement the owner
made.

In October 2026 an invoice was drafted at list price for a customer who had
been paying a dollar less per unit on every invoice since September. Nothing
in the order said so; the price lived only in that customer's invoice history.
The owner caught it and asked for a rule: look before you price.

The same month, a discount line on an old invoice turned out to encode a whole
agreement (the bundle at one price, single items at another, one item free),
which only made sense once the lines were read together.

## Decision

- Before drafting, read the customer's recent invoices (the last five to eight)
  and the unit price they actually paid for each item.
- If they have always paid list price, invoice at list without asking.
- If they have ever paid anything else (a lower unit price, a discount line, a
  free item), ask which price to use. Do not apply list price, and do not
  silently copy the old special price either: specials end, and the person who
  agreed one should say whether it still holds.
- Free goods are an owner decision. The agent never makes an item free on its
  own; free lines are always explicit.

## Consequences / trade-offs

- One extra read per order, and now and then one question in the chat. Cheap
  next to an invoice the customer disputes, or a credit note.
- Asking rather than copying means the agent will sometimes ask about a price
  everyone already knows. Once someone answers, the agreed price is recorded
  against the customer and the question stops.

## Where it lives

- `ops/tools.py`: `inv_prices()` ("what this customer has actually been
  charged: invoice at that, not at list") prints the agreed prices and the last
  unit price per SKU with the invoice it came from; `unit_price()` uses the
  agreed price over `LIST_PRICE` when drafting.
- `ops/db.py`: `stores.agreed_price`.
- `ops/policy.py`: `invoice prices` and `invoice history` are reads, so the
  check never costs a button; `invoice price` on an issued invoice needs one.
- Free lines are given with `--free SKU=qty` (for example the counter chiller
  CHL01) and invoiced at zero.
