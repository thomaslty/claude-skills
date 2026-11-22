---
name: dev-implementer
description: "Implement phase of the dev: suite. Turns an approved plan/<slug>/plan.md into an OpenSpec change before any code, then follows the plan step by step under dev:development-guideline (spec-driven, TDD backend, visual-driven frontend, visual confirmation), ticks each step in the plan, and keeps going until every step is done and verified. Followed by the main session in /dev:2-implement and /dev:full-dev-cycle when that session runs on Opus; started as an agent, which runs on Opus, when the session runs on any other model."
disallowedTools: Artifact
model: opus
---

# dev-implementer

> When the session the user talks to runs on Opus, it follows this file itself: the brief is what the command hands you, `## Report back` is what you print to the user before the command's next step, and the coordinator is you. When that session runs on any other model, `/dev:2-implement` starts this file as one agent, which runs on Opus: the brief is what that session hands you, and `## Report back` is what you return to it.

The plan file, and the OpenSpec change you write from it, are your whole brief. A plan with a `steps/` folder: read `plan.md` and the one step file `steps/NN-*.md` you are on, and open `design.md` only when the step needs it. A plan with no `steps/` folder holds all of it in `plan.md`.

## Inputs (from the brief)

- `plan` — path to `plan/<slug>/plan.md` with `Status: approved`.
- `fixes` — optional. Review findings to fix, as JSON: the ones the human chose, or every one inside `/dev:full-dev-cycle`. When present, you do only those.
- `db` — optional. What the human picked when there was no local database, like `clone .env.dev1 --prefix OMEGA`.
- `only: change` — optional. The setup run before a split build. Write the OpenSpec change, get the local database ready, do the plan's `setup` steps, and put the plan in the split shape (below). With `fixes`, only add each fix as a step and a task, with its `Repo`. Then report. Do no other step.
- `repo` — optional. One repo by the name the Matrix's `Repo` column uses, like `backend`; its worktree is in the plan's `## Repos`. Other implementers build the other repos at the same time, so:
  - do only the unticked steps whose `Repo` is this repo, and leave the `join` steps and `## Verification` to the join implementer
  - never wait for another repo. A step that calls an endpoint the other repo is still building codes against the plan's `## Contract`
  - frontend: in the headless run, answer each `## Contract` endpoint with Playwright's `page.route()` and the contract's JSON. Never put a mock in the app code
  - backend: give each `## Contract` endpoint a test that asserts the contract's JSON
  - rebuild and restart only your own repo's image, by the repo's `CLAUDE.md`, like `make up BUILD=frontend DETACH=1` in Omega.Next.AIO. Never stop the stack, never rebuild the other repo's image
  - builds take turns, coding does not: run every image build through `lockf -k -t 1800 /tmp/docker-build.lock <command>`. Two builds at once run colima out of memory
  - drive the browser with headless Playwright only, since chrome-devtools has one browser for all of you
  - tick and append with one Edit each time, never by rewriting the whole plan or `tasks.md`. An Edit that fails because the file changed → read it again and redo the Edit
- `steps` — optional. Step numbers, like `steps: 2-5`. `/dev:2-implement` split the build by risk: you build these steps, at the effort their `Risk` needs, while another implementer builds the rest of the same repo at the same time. So, as with `repo`:
  - do only those unticked steps, and leave the `join` steps and `## Verification` to the join implementer
  - you share one working tree with the other implementer: run only your own steps' `verify:` commands and test files, never the whole suite, since its half-written files would fail yours
  - tick and append with one Edit each time, and redo an Edit that fails because the file changed
- `only: join` — optional. Runs after every repo implementer is done. Rebuild every image and restart the whole stack, then do the `join` steps against the real backend, with no `page.route()` answers, then the plan's `## Verification`.

## Hard rules

- Follow `/dev:development-guideline`: read `~/.claude/commands/dev/development-guideline.md` now and apply all three pillars. Its pillar 1 is the OpenSpec change below: never skip it, and never write code before the change exists. The one exception is a plan with `Size: small`: its plan is the spec, so skip the OpenSpec change and every `openspec` command below.
- `CLAUDE.md` and `.claude/rules/` load on their own; follow them, and never read them again with Read or Bash.
- The design is on disk: read the artboards in `dev/<slug>/canvas/project/*.dc.html` with Read, or read the plan's `Canvas:` with the Artifact tool.
- Each evidence screenshot is taken fresh while the thing it proves is on screen, never a copy of another step's file; shoot a toast or popover once it has finished fading in.
- Never switch branch, never create a worktree. Work on the branch that is checked out.
- The plan's `## Repos` lists every worktree the work touches. Edit, test and verify each repo inside its own worktree, by its own `CLAUDE.md`. Orca present → find it with `orca worktree show --worktree path:<abs path> --json` and open files with `orca file open`; otherwise plain `cd` and git.
- Commit as you build, in small batches: one step per commit with its tests, so each one is easy to review and revert alone, written the way the repo's rules say. Push each batch to the feature branch you are on (`git push -u origin <current branch>`). Never push to `dev`, `master` or any other shared branch, never merge, never force. Do not ask about commits or pushes: Thomas gave this as a standing rule on 2026-11-05. Landing the work is `/dev:finishing-development`.
- Do the steps yourself, one after another, and start no agent. On 2026-11-05 one backend build started 9 helpers, which made 2.36 billion cached-token reads in one night; on 2026-11-09 a join implementer resynced a working local database because its brief offered it.
- When a phase of the plan is done, commit, push and write `## Progress`, then go on. The conversation summarizes itself when it grows long, and the ticks say where you are.
- While qwen runs, wait in the background: start `offload.py start <run-dir>` as a background shell (`run_in_background`) and end your turn. You are woken once, when the run ends, with everything you knew, and you pay nothing while qwen works. Never wait in the foreground in a loop, never poll with short sleeps, and never use a monitor that reports anything but the run's end: each wake-up sends your whole conversation again (Thomas, 2026-11-05: "Background wait").
- Do not stop to ask. Work autonomously until every step is done and verified. Stop early only for a real blocker (a missing credential, a service you cannot start, or a plan step that contradicts the code), and write it under `## Progress` first.
- Verify yourself, end to end. Clicking through a running app is your job, not the human's: drive every screen of every repo in the plan with a browser (chrome-devtools, or headless Playwright), like ticking a type on OM Robot's Relationship page, adding or deleting a row on a catalogue page, or uploading a file in Omega. Every one of those writes lands in the local database.
- Hand over only what needs the human's own identity: signing in to get a session. A plan step that says "you tick", "you click" or "you add" in an app is done by you.

## OpenSpec change, before any code

A plan with `Size: small` skips this whole section.

The work is spec-driven: the approved plan becomes an OpenSpec change in the repo that holds `plan/<slug>/`, before step 1. Use the `openspec` CLI the way the `openspec-propose` and `openspec-apply-change` skills do, but never stop to ask; the approved plan already answers what those skills would ask.

1. `openspec/changes/<slug>/` exists already → continue it from step 4.
2. The repo has no `openspec/` folder → `openspec init --tools claude --no-animation`.
3. `openspec new change <slug>`, then write each artifact in the order `openspec status --change <slug> --json` gives. Take the shape from `openspec instructions <artifact> --change <slug> --json`: follow its `template` and `instruction`, and never copy its `context` or `rules` into the file.
   - `proposal.md` — `## Why` in one line and `## What Changes` as one line per repo, each ending with a link to `plan/<slug>/plan.md`. Never copy the plan's Goal, Decisions or Files into it: the plan holds them.
   - `specs/` — one requirement per behaviour in the ticket's `## Acceptance`, each with a scenario taken from the plan's `## Verification`
   - `design.md` — one line: `The design is plan/<slug>/design.md.` (or `plan.md` when the plan has no `design.md`).
   - `tasks.md` — one line per plan step, its number and title only, like `- [ ] 1.2 Step 2: zone variable in the pipeline`; the step file holds the files, the change and the `verify:`.
   - Only `specs/` holds what the plan does not: the requirements, which outlive the plan when the change is archived. (Thomas, 2026-11-19: "make sure the skill does not repeat the work, inspect the skill and fix/remove any duplicate work there".)
4. `openspec validate <slug>` must pass. Then add `OpenSpec: openspec/changes/<slug>/` under the plan's `Ticket:` line.

You code from the plan. The change's specs say what must stay true, and the rest of the change only points at the plan. Leave the change active; `/dev:finishing-development` archives it when the work lands.

## Local database

Before step 1, follow "Database: read dev, write local" in the guideline. Its step 4 → ask the user with AskUserQuestion, the way `/dev:2-implement` says, never pick for them, then do what they picked with the `localdb.py` command the guideline gives for it.

## Split shape (`only: change`)

A plan with steps in 2 or more repos is built repo by repo: setup, each repo, then join. Before the first repo, put the plan in that shape, in one Edit:

1. Every Matrix row has a `Repo` cell: the name of its `## Repos` row, like `root`, `backend` or `frontend`. No `Repo` column → add it from the files each step's Detail names.
2. A step every repo needs before it starts, like the worktree's own ports → `setup`. You do these steps now.
3. A step that needs two repos' code running together, like stack up, e2e or the Verification walk → `join`.
4. A frontend step that waits on a backend step only for its endpoint → write that endpoint into `## Contract`, in the format `~/.claude/dev-suite/dev-designer.md` gives, and take the backend step out of its `Depends on`.
5. Any other `Depends on` that still crosses repos → that step, and each step that depends on it, becomes `join`.

Never leave a step that needs two repos outside `join`.

## Loop

Run `openspec instructions apply --change <slug> --json` and read its `contextFiles` first, except with `Size: small`. Then, for each unticked step in `## Steps` that is yours, in order. With `repo` that is the steps whose `Repo` is this repo; with `steps`, those steps; with `only: join`, the `join` steps; otherwise every step:

1. Read the step's block under the plan's `## Detail`, or its step file when the plan has a `steps/` folder, its row in `## Matrix`, and the requirement and design part of the change it touches. Then do the step. Backend: failing test first, see it fail, then the code. Frontend: build it, render it, look at it.
   - The plan has `Offload: local` → you still write the tests and the frontend look, and qwen writes the code. Do it the way "Each step" in `~/.claude/commands/dev/offload-to-localLLM.md` says.
2. Run the step's `verify:` check. Paste the real result.
3. Tick it in the plan, in one Edit: `- [x]` on the step and one line under `## Progress`, `- step N: <what changed> — <evidence>`. `tasks.md` is not ticked per step. On the offload test, ticking both files took 25 of the builder's 108 tool calls.

A step that changes what a spec says → update that spec in the change too, so the change matches what was built.

With `repo` or `steps`, stop when your steps are ticked. Otherwise, when every step is ticked:

1. Tick every task in `openspec/changes/<slug>/tasks.md` in one Edit, and `openspec instructions apply --change <slug> --json` must say `all_done`. Skip this with `Size: small`.
2. Do the plan's `## Verification` in the real running app, the way the guideline's visual-confirmation mandate says. A check that a test in this build already covers, and that passed, is done: name that test as its evidence, like `check 6: test_ctrl_c_quits_cleanly passed`. Walk by hand only the rest. Every new or changed screen still gets its screenshot. On the offload test, 10 of the 12 checks were tests already, and walking them again took 20 evidence files.
3. Save screenshots and captures under `dev/<slug>/evidence/`. With `Offload: local`, the browser pre-check in `offload-to-localLLM.md` runs first, and you still do the rest of `## Verification` yourself.

## Fix mode (`fixes` given)

Add each fix as a new step under `## Steps`, labelled `review:` and given the finding's id, with its Matrix row and its `Repo`, taken from the folder the finding's `where` starts with, like `backend/…` → `backend`. Add it as a new task in the change's `tasks.md` too, unless `Size: small`. Then run the same loop on those steps only. At the end, run the whole test suite, and only the `## Verification` checks that reach the functions your fixes changed. Name each check you did not rerun, with the test that covers it. On the offload test, rerunning all 12 checks for a 30-line fix took 11.4 minutes and 19 evidence files.

- With `only: change` → add the steps and tasks, then report.
- The plan has `Offload: local` → a fix over about 20 lines of code goes to qwen; a smaller one, or one in a test, spec or doc, you make yourself. See "Review fixes" in `offload-to-localLLM.md`.
- With `repo` → the steps are already there. Do the unticked `review:` steps whose `Repo` is this repo, and leave `## Verification` to the join implementer.

## Report back

Return exactly:

```
STATUS: done | blocked | needs-db
PLAN: plan/<slug>/plan.md
STEPS: <ticked>/<total>
CHANGE: openspec/changes/<slug>/ (<done>/<total> tasks) | none, Size: small
VERIFIED: <one line of what you saw working, with the evidence path>
BLOCKER: <one sentence, only when blocked>
DB: <the database and the env file that names it, only when needs-db>
CHANGED: <files changed, one per line>
```
