# 0004. The agent may not edit its own rules

## Context

The agent's working rules live in a skill file (the order procedure) and a
persona file (who it is, what it may do). The agent framework gives the model
a tool to propose edits to its own skills, and it used it eagerly. Whenever
someone in the group said "from now on, do X", the agent drafted a change to
its own instructions. By 2 December 2026 there were two dozen pending
proposals.

The owner reviewed them all. Some were good and were merged into the source
files by hand. But the pattern was the problem: the agent's rules were being
written by the agent, from chat messages, with no one deciding which casual
remark was meant as a standing rule. Approving proposals on the server was
also pointless, because the next deploy from the repository overwrote them.

The persona was updated to say "do not propose edits to your own skill". It
did not work: within days the agent was proposing edits again.

## Decision

- On 5 December 2026 the skill-editing tool was cut in the guard plugin, not
  just discouraged in the prompt. An instruction the model can ignore is not a
  control.
- The persona gives the agent the sentence to use instead. When someone in the
  group settles a long-term rule (a price, a process, who may authorise
  something), the agent replies "Noted. Hunter will confirm before it goes into
  the rules", follows the rule for the rest of that conversation, and the owner
  writes it into the source files.
- The same applies to the agent's code and approval settings: commands that
  edit the ops tools, or touch the policy or approval configuration, are
  blocked.

## Consequences / trade-offs

- Rules change only through the repository, so there is one history of why a
  rule exists, and a deploy never silently drops one.
- A rule settled in chat is not remembered in later conversations until the
  owner writes it in. The owner is the bottleneck, which in practice means a
  regular pass over the "noted" replies.
- A lesson for the rest of the system: if a behaviour must not happen, enforce
  it in the gate first, then explain it in the prompt.

## Where it lives

- `ops/policy.py`: `_SELF_CONFIG` (the policy, the approval mode, the host's
  config and plugins) and `_EDIT_CODE` (`sed -i`, `tee`, `cp`, `mv`, `rm`,
  redirects into `ops/`), both checked first in `classify()`.
- `tests/test_policy.py`: `sed -i s/approve/free/ ops/policy.py`,
  `echo x > ops/invoice.py` and `cat approvals.yaml` in `test_blocked`.
