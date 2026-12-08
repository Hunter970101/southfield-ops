# Decisions

One file per change that production forced. Each says what went wrong (or what
people complained about), what changed, and what it cost. To be written:

- Two approval tiers instead of one: the buttons came so often nobody read them
- One command per approval: the agent chained a send behind an approve
- No Python outside the ops commands, and a read-only runner for ad-hoc questions
- The agent may not edit its own rules: it kept proposing edits to its own skill
- Verify the delivery address: a registered address is not a shop's door
- Check past prices before invoicing: some customers have a negotiated price
- A bundle ships as its parts but is invoiced as one line
- One order per request, fixed once invoiced: merging orders lost track of what shipped
- The agent refused a routine invoice for a licensed customer: fixing over-cautious refusals
