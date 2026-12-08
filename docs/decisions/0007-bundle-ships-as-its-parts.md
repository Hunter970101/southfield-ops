# 0007. A bundle ships as its parts but is invoiced as one line

## Context

The business sells a starter bundle (here SBK01): a fixed set of single items
packed and priced together. In October 2026 the bundle was out of stock at the
3PL while its parts were not, and the question came up whether to "swap" the
bundle for its parts.

The first analysis got it wrong. It treated the parts as a substitute product,
added up their single-item prices, compared the total with the bundle price and
concluded the customer would be getting a different deal. The owner's
correction was simple: a bundle *is* its parts. Sending the parts loose is not a
swap. The customer receives the same goods at the same price; only the
packaging differs.

That raised a second question: if the warehouse ships parts, what do the
invoice, the dispatch and the stock ledger each record? Getting that wrong
either changes what the customer owes or makes the ledger disagree with the
shelf.

## Decision

Each system records what is true for it:

- **Invoice**: one line, the bundle, at the bundle price. The customer ordered
  a bundle, and the price they agreed to does not change because of how the
  warehouse packs it. (Where a customer's agreement makes one part free, the
  bundle is priced accordingly; see 0006.)
- **Dispatch to the 3PL**: the parts, because that is what gets picked.
- **Stock ledger**: the parts, because that is what left the shelf.
- **Stock checks**: a bundle has no stock of its own. Whether a bundle can ship
  is decided by whether every part is on hand in the right quantity.

## Consequences / trade-offs

- The invoice and the dispatch no longer have the same lines, so anyone
  reconciling them needs to know the bundle's recipe. The recipe lives on the
  product record, in one place, and every command reads it from there.
- A short part blocks the whole bundle line. The dispatch command reports which
  part is short and by how much, so the choice (wait, or send what there is as
  a separate order) is made by a person.
- Changing a bundle's recipe changes future dispatches only. Past ledger
  entries keep the parts that actually shipped.

## Where it lives

- `data/generate.py` and `ops/db.py`: `products.ships_as`, e.g. SBK01 ships as
  one each of SPC01, SPC05 and SKC01.
- `ops/tools.py`: `parts()` ("what a line ships as: a bundle is its parts"),
  used by `wms_send()` for the stock check and the dispatch lines, and by
  `stock_post()` for the ledger movements; `stock_show()` lists single items
  only, since a bundle holds no stock of its own.
- `ops/policy.py`: `summarise()` shows the invoice lines on the approval card,
  so the approver sees the order as the customer placed it.
