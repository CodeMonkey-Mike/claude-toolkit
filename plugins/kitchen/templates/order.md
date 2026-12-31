# Order <id>: <what you want, in a few words>

_From: <who and when, or the roadmap item>. Start the chef in the repo with `claude --agent chef` and give it this
file's path, or run it unattended: `python <toolkit>/plugins/kitchen/scripts/run_order.py <this file's path>`, with
`watch_order.py <this file's path>` beside it._

## What I want

<The outcome, as rules that can each be checked. Say what "done" looks like for the whole order.>

## The pieces, if you already know them

<Optional. A list the chef can turn into tickets, about ten at most. Each gets a pull request into the
order's branch, and the order goes into the default branch as one.
Leave it out and the chef splits the work itself.>

## Rules for this order

- Edit only: <paths>. Don't touch: <paths>.
- <Anything the chef must not decide alone: list it, and it lands on the ledger's "Waiting on Mike" line.>

## Done means

- <The check command(s) that must pass, and what the taster must show for each ticket.>

## Merge

<The merge rule for this order, e.g. "on the reviewer's approval", or "wait for me".>
