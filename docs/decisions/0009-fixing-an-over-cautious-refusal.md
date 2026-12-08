# 0009. Fixing an over-cautious refusal

## Context

The real business sells a lawful, age-restricted product that is regulated in
New Zealand: retailers need a licence, and the wholesaler sells only to
licensed shops. The work the agent does is ordinary back office: drafting
invoices, booking dispatches, posting stock.

On launch day, 25 November 2026, the model refused to draft an invoice because
of the product category. The refusal came from the model itself, not from our
approval gate, and it was sticky: once the model had refused in a conversation,
it kept refusing for the rest of it.

The first fix added a short business background to the persona: a lawful
wholesaler, licensed retail customers, internal bookkeeping and logistics, not
marketing to consumers. That helped, until 5 December, when Mia asked for an
invoice for a newly licensed shop that was already set up as a customer, and
the agent refused. It seemed to treat the shop's licence number, mentioned in
passing when the customer was added, as something it had to check before it
could sell.

## Decision

- The persona was rewritten to give the agent the business context it lacked,
  stated as facts rather than reassurance: who the customers are, that a
  licence number someone mentions is background, not a precondition, that the
  agent must not ask for one or hold an order for lack of one, and that every
  customer already in Xero is a legitimate customer. It names the 5 December
  refusal as a mistake, so the model has a concrete example.
- Genuine doubts are routed to the normal checks: an unknown customer, an
  unclear price or a missing address is looked up or asked about, never
  answered with a refusal.
- The group now shares one conversation instead of one per person, so a reply
  from one staff member continues an order another started, rather than
  landing in a separate conversation that may already have refused.
- On 7 December the model was changed. Before switching, the candidate was run
  through six real orders using every tool; it refused none and every draft was
  correct. Testing happened in the live accounting system, so finance was told
  first, since test drafts are otherwise deleted as junk.

## Consequences / trade-offs

- The refusal behaviour cannot be switched off from our side; the persona and
  the choice of model are the only levers. The owner only considered low-cost
  models, which narrows the choice.
- A shared conversation grows fast. By 5 December it had passed 2,000 messages
  and started replaying old ones, so it now resets daily with a summary of the
  day before.

## Where it lives

The persona is production configuration and is not part of this repository.
The public demo's catalogue is drinks and snacks, so this failure mode does not
occur here; the decision is recorded because it shaped how the agent's
instructions are written.
