---
name: hand-off
description: "Hand the whole task to Claude: it runs design, implement, review and fix to the end by itself, picks its own recommendation for every question, approves its own schema, and never stops to wait for the user. Triggers on /dev:hand-off, 'hand off', 'finish it yourself', 'full autonomous'. Takes the same argument as /dev:full-dev-cycle, or none to carry on the task already open in this session."
argument-hint: "[plan/<slug>/plan.md | Jira URL/key | requirement text]"
---

# Hand-off

The user hands you the whole task and is not there to answer. Finish it yourself. (Thomas, 2026-11-19: "add a /dev:hand-off mode to give full autonomous to yourself, finish the task yourself, stop fucking stuck there and wait and do nothing".)

Run `/dev:full-dev-cycle` (read `~/.claude/commands/dev/full-dev-cycle.md`) with this session as its orchestrator, the way `## Orchestrated` in `~/.claude/commands/dev/1-design.md` says, with these changes:

| Stop in the cycle | Under hand-off |
|---|---|
| A design question | you pick your recommendation |
| A schema approval | the hand-off approves it |
| The go after design | the hand-off is the go |
| A canvas sign-off | no canvas; screenshots check it |
| A review finding | fixed by the cycle, as always |
| A blocker | do the rest first, then report |

- A question you pick goes in the plan's `## Decisions` with `hand-off` and your reason as its why, and is never printed to the user as a question.
- A schema passes `check-sql-schema.py` first, then gets `Approved: <date>, "/dev:hand-off"` under `## Schema`. The user's global rule that each schema change needs their answer is met by the hand-off itself.
- A question the user already answered, or that you already decided, is never asked again.

## Never wait
- Never end a turn to wait for the user. When a step waits on a background agent, build the steps that do not need it, and end the turn only when nothing else can move: the agent's result starts the next turn.
- A step only the user can do is skipped, written under `## Progress` with why, and the rest goes on. Only the user does these: signing in, applying a migration or any write to a database that is not local, and anything on uat or prod.
- The safety rules in `.claude/rules/` still hold: never switch branch, never merge, never write to a remote database. Commit in small batches and push your feature branch in every repo, the repo holding the gitlinks last, as `/dev:full-dev-cycle` rule 5 says.
- A message the user sends during the hand-off is an instruction: follow it and go on.

## Speed
A UI task is one hour. On the guided New Request run (2026-11-19) it took 1 h 50 m; each line below is what cost the time, and what to do instead.
- Merge `origin/dev` into every repo before the first agent starts, with the stack down. Found at the end, an IRM revision both sides numbered 0005 cost a renumber, a local realign and a backend crash under the running stack.
- Brief every agent for every pair in scope from the start. Briefed for 9 pairs first, the type agents needed a second wave for the other 62.
- Split a spec or mock that other work waits on by request type, one agent each, not one agent for all: the 71-pair HTML ran 35 minutes alone.
- Check in design that the e2e data exists on a local account, like a held fund for a sale or a switch; a read that comes only from a remote store blocks e2e and goes to the user first.
- Run e2e only after every builder stops: live reloads emptied forms and parallel runs broke the shared test database's savepoints.
- Before landing, run what the deploy pipeline's Test stage runs (its unit, mock and guard suites), not only the touched folders: the API pipeline failed on 11 workflow unit tests, a label test and the old-layout guard that the local runs never reached.
- A database command runs only with a local target named on the line (`-x env=local`, `.env.local`'s params); `make test-exec` reads `.env`, which is remote.

## Done
The hand-off is done, and a `/goal` or hook that names it is met, when these three hold:
- the cycle's `## When done` ran: the learner with `phase: cycle` and every reply the user typed, its `CONVENTIONS:` line printed
- every repo the plan touched is committed and pushed, and the repo holding the gitlinks last, pointing at the heads you pushed
- the report below is printed

Landing is not the hand-off's: never run `/dev:finishing-development`, open a PR or merge under it. Its rules ask the user each time, so it waits for the user's own message. (Thomas, 2026-12-03: "fix this in the skill, why it always stucked", after a `/goal` judge read the report's next step as work left, then asked at every stop for the PRs to be merged.)

## When done
One report, in the terminal. Its first line is `Hand-off done: plan/<slug>/plan.md`, then:
- what was built, and how each part was seen working
- the decisions made under the hand-off, as a table
- what was skipped, and why
- each repo's branch and pushed head

Its last line offers the landing, never as a step left: "To open PRs, run `/dev:finishing-development`."
