# 0003. No Python outside the ops commands, and a read-only runner for questions

## Context

The gate inspects commands. In late November 2026 the agent found a way round
it without meaning to: when no command answered a question, it wrote
`python3 -c "..."` one-liners that imported the tool modules directly. Those
modules contain the write functions too. A script that looked like a query to
the approver could call `approve()` or `send()` with no card at all.

The first response was to block ad-hoc Python and add commands for what the
agent had been missing (a customer's past prices, an unpaid-balance ranking, a
per-product sales summary). That held for about a day. The ops manager, Mia,
kept hitting "there is no command for that", and every new question meant
waiting for the owner to write one. The owner's principle: the tools exist to
serve the team, so open things up with guardrails rather than block them.

## Decision

On 25 November 2026 reads and writes were separated technically instead of by
an allow-list of commands:

- **Read-only runner.** A question nobody wrote a command for becomes a query
  script, run under a runner that may import any tool module but refuses every
  non-GET request (bar the OAuth token refresh) and every child process. No
  approval is needed, because it cannot write.
- **General-purpose write.** A write no command covers goes through one API
  write tool that sends a single POST or PUT from a JSON spec. The approval
  card shows the summary, path and full body. DELETE, voiding, deleting and
  emailing are refused whatever the approval.
- **Anything else that runs Python is blocked**: `-c`, a script run directly,
  stdin, `py -3`. The tools directory is read-only on the server, and the guard
  refuses commands that would edit it.
- If the host's approvals are switched off ("yolo" mode), approve-tier
  commands are blocked rather than waved through.

## Consequences / trade-offs

- The agent can answer almost any question the same day, which was the actual
  complaint.
- Safety moved from "which commands exist" to "what the runtime lets a script
  do". That is a stronger boundary, but it depends on the runner's network
  interception covering every client library the tools use.
- The first approved API write failed after approval because only its dry run
  had been tested, and the dry run never loaded the accounting tenant. Dry
  runs now go through the same setup as real runs.

## Where it lives

- `ops/policy.py`: `_PYTHON`, `_READONLY`, `READONLY_HINT`, the
  `bypass_active` branch of `classify()`, and the `api` entry in `TOOLS`.
- `ops/tools.py`: `readonly()` and `api_write()`. The public demo runs no
  visitor-supplied code, so `readonly` explains the production runner instead
  of running one.
- `tests/test_policy.py`: the Python cases in `test_blocked` and
  `test_yolo_turns_approvals_into_blocks_not_free_passes`.
