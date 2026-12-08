# Decisions

One file per change that production forced. Each says what happened (or what
people complained about), what changed, what it cost, and where the change
lives in this repository. The business names are fictional (see the main
README); the incidents, dates and rules are the real ones.

| # | Decision | Forced by |
|---|---|---|
| [0001](0001-two-approval-tiers.md) | Two approval tiers instead of one | The buttons came so often people stopped reading them |
| [0002](0002-one-command-per-approval.md) | One command per approval, and the card shows what it approves | Chained commands, and a card that showed only a file name |
| [0003](0003-no-python-outside-ops-readonly-runner.md) | No Python outside the ops commands, and a read-only runner for questions | Ad-hoc scripts could reach write functions; staff kept hitting "no command for that" |
| [0004](0004-agent-may-not-edit-its-own-rules.md) | The agent may not edit its own rules | Two dozen self-proposed rule edits, and a prompt rule it ignored |
| [0005](0005-verify-the-delivery-address.md) | Verify the delivery address | A parcel sent to a registered office, and a pickup booked as a courier delivery |
| [0006](0006-check-past-prices-before-invoicing.md) | Check past prices before invoicing | An invoice at list price for a customer on a negotiated price |
| [0007](0007-bundle-ships-as-its-parts.md) | A bundle ships as its parts but is invoiced as one line | A bundle out of stock while its parts were not |
| [0008](0008-one-order-per-request.md) | One order per request, fixed once invoiced | A voided dispatch nobody noticed for days |
| [0009](0009-fixing-an-over-cautious-refusal.md) | Fixing an over-cautious refusal | The model refused a routine invoice for a licensed, existing customer |
| [0010](0010-remind-only-after-scanning.md) | Remind only after scanning | Reminders about work already done |

## Timeline

- **October 2026**: the pipeline runs with an assistant on the owner's machine.
  0005, 0006, 0007 and 0010 come from this period.
- **25 November 2026**: the agent goes live in the team's Telegram group, behind
  an approval gate. 0002, 0003 and the first half of 0009 follow within days.
- **2 December 2026**: approval tiers (0001); the reviewed rule proposals are
  merged (0004).
- **5 to 9 December 2026**: the skill-editing tool is cut (0004), the persona is
  rewritten and the model changed (0009), and the orders table goes live (0008).

## Format

Each file has four parts: **Context** (what happened, with the month),
**Decision**, **Consequences / trade-offs**, and **Where it lives** (the file and
function in this repository that carries the rule).
