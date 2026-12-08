# 0005. Verify the delivery address

## Context

In October 2026 an order for a shop in the south was dispatched to the
company's registered office instead of the shop. Every source the pipeline
trusted agreed on the wrong address: the contact in Xero had been filled in
from a row in the store master that held the registered address in the shop
address column. The shop's real address was on other rows of the same sheet,
and its trading name even contained the street it is on. The order had no
phone number and no named receiver, so nobody caught it. The courier held the
parcel at a depot in another town waiting for instructions, and the owner had
to give the 3PL the correct address.

A few days later the opposite mistake happened. A staff pickup (we collect
from the 3PL and deliver ourselves) went to the 3PL with the customer's address
still on it, with "pickup" written only in the delivery notes. The 3PL did the
obvious thing and booked a courier.

## Decision

- A shop has two addresses, and they are kept apart: the shop's physical
  address (where goods go) and the company's registered address (where letters
  go). The registered address is never used for delivery.
- Before the first dispatch to a shop, the address is checked against the full
  store master (shop name, legal name and street), against a map search for
  the shop, and against earlier dispatches to it. If any of them disagree, ask;
  do not send.
- An order with no confirmed delivery address is held, and the dispatch command
  refuses held orders of that kind. It is one of the few holds that actually
  stops a dispatch (see 0008).
- A pickup order carries no customer address or phone at all. The address
  block says pickup, so there is nothing for the 3PL to ship to.

## Consequences / trade-offs

- A new shop's first order can wait a few minutes for someone to confirm the
  address. Orders with no phone and no receiver are the ones most worth
  checking.
- The rule is only as good as the store master. When a check turns up a bad
  row, it is fixed on the spot so the next order does not repeat it.

## Where it lives

- `ops/tools.py`: `orders_new()` puts an `address` hold on any order whose
  shop has a registered address that has not been confirmed
  (`--address-confirmed` clears it); `wms_send()` refuses orders held for
  `address` or `manual`.
- `ops/policy.py`: `summarise()` prints "Deliver to: ..." or "PICKUP by ..."
  on the dispatch card, so the approver sees where the goods are going.
- `ops/db.py`: `stores.registered_address`, separate from the shop address.
