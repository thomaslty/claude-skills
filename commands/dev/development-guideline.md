---
name: development-guideline
description: "Use when starting or planning any development work on this project — implementing a feature, enhancement, or bug fix, deciding how to build something, or before claiming work is done. Establishes the mandatory methodology: proposal-driven planning, TDD for backend, visual-driven development for frontend, and non-negotiable visual confirmation of every feature and every bug fix."
---

# Development Guideline

## Overview

The development constitution for this project. Three pillars, no exceptions:

1. **Proposal-driven** — every change starts as an OpenSpec proposal before any code. A small ticket's plan (`Size: small`) is its proposal, with no OpenSpec change.
2. **Backend = Test-Driven Development (TDD)** — failing test first, then code.
3. **Frontend = Visual-Driven Development (VDD)** — build against the rendered UI, confirm on screen.

**Every feature and every bug fix is confirmed in the running app before you call it done** — tests passing is not the same as seeing it work.

**Read dev any time, write to a local database only** — see "Database: read dev, write local" below. Every phase of the `dev:` suite follows it, explore and design included.

## When to Use

- Starting any feature, enhancement, or bug fix on this project
- Deciding how to approach an implementation
- Before declaring any feature "done" or any bug "fixed"

Use at the start of development work, and again before claiming completion.

## The Three Pillars

| Phase | Layer | Method | Definition of done |
|---|---|---|---|
| Plan | All | Proposal-driven | Approved proposal exists |
| Build | Backend | TDD | Failing test → code → green |
| Build | Frontend | VDD | UI built, seen on screen |
| Verify | All | Visual confirm | Seen working in real app |
| Finalize | All | Archive | Change archived |

### 1. Proposal-driven planning

No code before a proposal. The lifecycle is **propose → apply → archive**:

1. **Propose** — use `opsx:propose` (or `openspec-propose`) to create the change and its artifacts (proposal, design, specs, tasks).
2. **Apply** — implement with `opsx:apply`.
3. **Archive** — once the change is fully implemented and visually confirmed, finalize it with `opsx:archive` (or `openspec-archive-change`) to fold its specs into the baseline and move the change out of the active set.

In the `dev:` suite you code from one document, `plan/<slug>/plan.md`, the `/show-plan` view written down by `/dev:1-design`. The OpenSpec change `/dev:2-implement` writes in `openspec/changes/<slug>/` before any code holds only what the plan does not: the spec requirements, which outlive the plan when the change is archived. Its proposal, design and tasks point at the plan instead of copying it, and the approved plan does not replace it. (Thomas, 2026-11-19: "make sure the skill does not repeat the work, inspect the skill and fix/remove any duplicate work there".)

The one exception is a plan with `Size: small`: one repo, no database change, no outside API, no new web screen and nothing on `.claude/risky.md`. Its plan is the spec, and no OpenSpec change is written. On the offload test, the change for a Snake game was 20.6 KB that only repeated the plan.

If more than one proposal will be created in this session, use `dev:parallel-development`.

### 2. Backend — Test-Driven Development

Write the failing test first, watch it fail (RED), write minimal code to pass (GREEN), refactor. No production code without a failing test.

**Test the real path, never a perfect sample.** A test sends a real request through the route, the service and the engine on seeded rows, the way production does, and a playwright test drives the real page on the local stack's own API; a defect it finds is fixed in the code. Never feed the unit a hand-built input or a made-up `page.route` answer: it only proves the sample. Thomas, 2026-11-19: "you are basically bypassing it by creating upfront perfect sample, in real life, nothing is perfect, that is the exact reaon that needs testing (either through backend pytest or frontend playwright). such operation defeat the value of testing". Why: the Holder-18 rule passed its hand-built test, then failed the proof check on the first live request. A real run checks the rule too: that its code is right and that it is sufficient, with no field or scenario missing; fix what it finds in the rule and teach it to the prompt that writes rules, so the next one avoids it. Thomas, 2026-11-19: "by sending the rule test into real engine, you can validate whether the rule is created correctly, like by checking python code, and check whether the rule is sufficient, like not missing a field or scenario / this way, you can also help to adjust the system prompt".

### 3. Frontend — Visual-Driven Development

Build the interface, render it, and iterate against what you actually see — not against assumptions.

Drive the real UI with the **chrome-devtools MCP in headed mode** — the default and preferred tool for all visual testing. Reach for playwright only when chrome-devtools cannot do the job.

**Headed mode is the default, not an escape hatch.** chrome-devtools drives a real headed Chrome you (and the user) can watch: its a11y-tree snapshots (`take_snapshot`) give direct element control and state verification without a screenshot+read round-trip per action. Use text snapshots to iterate; reserve `take_screenshot` for visual design checks and for the final visual-confirmation evidence.

### When chrome-devtools will not start

`The browser is already running for …/chrome-devtools-mcp/chrome-profile` means another Chrome holds the MCP's shared profile. You do not skip the check, and you do not fall back to playwright or a headless script. You fix it, then use chrome-devtools:

1. Run `~/.claude/scripts/dev/chrome-devtools-unlock.sh`. It turns on `--isolated` in the plugin's `.claude-plugin/plugin.json`, so every new session gets its own profile, and it prints who holds the profile now. Plugin updates undo the flag, so run it every time.
2. `orphan` or `this session's own` → run it again with `--kill`.
3. `another live session` → do not kill it. Ask the user once: close that session's browser, or restart this session (a new session starts with `--isolated`).
4. Retry the chrome-devtools call. If the tools still fail, reconnect this session's MCP through Orca:
   - `orca terminal send --terminal "$ORCA_TERMINAL_HANDLE" --text "/mcp" --enter`
   - read the menu with `orca terminal read --terminal "$ORCA_TERMINAL_HANDLE" --screen --json`
   - send `$'\e[B'` (arrow down) until `❯` is on `plugin:chrome-devtools-mcp:chrome-devtools`, then `$'\r'` twice to pick `Reconnect`

Never stop Chrome or an MCP server with `pkill` by name. That once killed another session's browser. Kill only the exact PID the script prints.

## Database: read dev, write local

Reading dev is always fine, in every phase, like a SELECT on the rows an idea touches. Anything that writes runs on a local database only: the app, the tests, every migration and seed script. Never write to a real env, dev included, and never touch prod or uat, not even to read. A plan step that says "on dev" means on the local copy.

Before the first write, find the local database the work needs:

1. The work writes to no database → skip this section.
2. The project has its own local setup → use it, start it if it is down, like Omega's `backend/local_db/` (`make localdb-up localdb-schema localdb-data`) or OM.Robot's `docker-compose.local.yml` with `.env.local`.
3. A copy is already on the toolkit server → use it. `uv run ~/.claude/scripts/dev/localdb.py list` shows them.
4. None of these → ask the human which of these, never pick for them, and never fall back to the real one:
   - clone only what the work reads, offered first → the base copy, then just the tables and rows the steps read, like `make local-db set ENV=dev5` then `make local-db sync ONLY="ev.currency ev.security:tenant_id=503"` in Omega.Next.AIO; a whole copy costs far more time than the few look-up tables a feature needs (Thomas, 2026-11-10: "please also suggest to use selective rows / tables to speed up the development time")
   - clone it all from dev → `localdb.py clone <db> --from .env.dev1 --prefix OMEGA`. It reads dev once, writes nothing there, and refuses prod.
   - a file → `localdb.py load <file> <db>`, for a `.sql`, `.bacpac` or `.dacpac`
   - empty → `localdb.py create <db>`, then the project's own migrations

Then point the app at it:

- Never edit `.env`. Use the project's override like `.env.local`, or `ENV_FILE=local_db/.env.local`, or env vars on the command line. `localdb.py env <db>` prints the lines.
- A clone copies rows that point at real envs, like OM.Robot's `omega_env` and `omega_zone` holding DEV's hosts, or Omega's `om.app_setting` holding `AUDIT_SQL_HOST` and `LAKEHOUSE_SQL_SERVER`. Disable them, or point them at 127.0.0.1, before the app starts.
- Before you call anything verified, check the app talks to 127.0.0.1 only: `lsof -nP -a -p <pid> -i TCP`.

## The Visual-Confirmation Mandate (non-negotiable)

"It compiles", "tests pass", and "the code looks correct" are not visual confirmation.

Before any feature is "done" or any bug is "fixed", you MUST:

1. Run the actual app (use the `run` skill / the project run command).
2. Exercise the feature — or reproduce the now-fixed bug path — in the running app.
3. Capture visual evidence: a screenshot of the UI for frontend; the real rendered output/response for backend.
4. Confirm the evidence shows the expected behavior, then say so plainly with the evidence.

For UI: screenshot via chrome-devtools (`take_screenshot`) driving headed Chrome — the preferred path (playwright `browser_take_screenshot` only as a fallback). For backend with no UI: exercise the real running endpoint/flow and show the actual response — not just a unit-test assertion.

### Red Flags — STOP, you are about to skip visual confirmation

- "Tests pass, so it works" → tests ≠ seeing it work
- "The change is trivial / obvious" → trivial changes break too
- "I confirmed something similar already" → confirm THIS change
- "No time / I'll confirm later" → later = never; confirm now
- "I can't easily run the UI" → make it runnable; do not skip
- "The diff clearly fixes it" → reproduce the fixed path on screen

**All of these mean: run the app and visually confirm before claiming done.**

### Rationalization table

| Excuse | Reality |
|---|---|
| "Unit tests cover it" | Tests pass while UX breaks |
| "Too small to verify" | Small changes cause regressions |
| "Backend has no UI" | Show real response from running app |
| "Verified in a prior run" | Each change needs its own proof |
| "Confirm before merge later" | Unconfirmed = not done; no merge |
| "chrome-devtools is locked, use a script" | Unlock it, see above |

## Cross-References

- Multiple proposals in one session → `dev:parallel-development`
- Proposals / changes → `opsx:propose`, `opsx:apply`, `opsx:archive`
- Driving / screenshotting the UI → chrome-devtools-mcp:chrome-devtools (headed, preferred); playwright as fallback
- Running the app / confirming behavior → `run`, `verify`
- Local database → `uv run ~/.claude/scripts/dev/localdb.py`, run with no command for its help
