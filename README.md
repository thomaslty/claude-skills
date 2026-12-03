# Claude Code Custom Skills

Custom slash commands and plugins for [Claude Code](https://docs.anthropic.com/en/docs/claude-code).

## Components

### Skills

Skills live in `skills/`. Copy to install:

```bash
cp -r skills/explore ~/.claude/skills/explore
cp -r skills/propose ~/.claude/skills/propose
cp -r skills/review ~/.claude/skills/review
cp -r skills/stay-in-discussion ~/.claude/skills/stay-in-discussion
```

| Skill | Description |
|-------|-------------|
| [/explore](skills/explore/) | Read-only thinking partner — explore ideas, plan approaches, and stress-test designs without touching code |
| [/propose](skills/propose/) | Sequential 3-agent pipeline (explore, engineer, verify) — vetted solution proposals with online fact-checking, read-only |
| [/review](skills/review/) | Comprehensive code review with 6 parallel sub-agents (quality, reuse, truthfulness, efficiency, security, best practices) |
| [/stay-in-discussion](skills/stay-in-discussion/) | Talk and read only — nothing changes until you say go |

### Commands

Slash commands live in `commands/`. Copy to install:

```bash
cp commands/commit.md ~/.claude/commands/commit.md
cp commands/show-plan.md ~/.claude/commands/show-plan.md
cp -r commands/dev ~/.claude/commands/dev
cp -r commands/hfv ~/.claude/commands/hfv
cp -r commands/orca ~/.claude/commands/orca
cp -r commands/homelab ~/.claude/commands/homelab
cp agents/*.md ~/.claude/agents/
cp -r dev-suite ~/.claude/dev-suite
mkdir -p ~/.claude/scripts && cp -r scripts/dev ~/.claude/scripts/dev && cp -r scripts/orca ~/.claude/scripts/orca && cp -r scripts/homelab ~/.claude/scripts/homelab
cp -r hooks ~/.claude/hooks
```

The `dev:0-explore` … `dev:full-dev-cycle` commands need `agents/`, `dev-suite/` and `scripts/dev/` too: the session follows the phase prompts in `~/.claude/dev-suite/`. Every phase talks to you in the terminal; none builds an HTML page. The `orca:` commands need `scripts/orca/`. The `homelab:` commands need `scripts/homelab/` and read the machines from `homelab-map.md` in the folder you run them from. The hooks run only when `~/.claude/settings.json` lists them.

| Command | Description |
|---------|-------------|
| `/commit` | Git commits without the Co-Authored-By trailer |
| `/show-plan` | Show the full current plan — goal, dependency graph, matrix table, worked detail per step |

#### `dev:` — development lifecycle and code review

| Command | Description |
|---------|-------------|
| `/dev:help` | Quick-reference card for the `dev:` namespace |
| `/dev:development-guideline` | Mandatory methodology — proposal-driven, TDD backend, visual-driven frontend |
| `/dev:parallel-development` | Write several proposals, then build each in its own git worktree, one after the other, and merge |
| `/dev:finishing-development` | Archive, then land each repo by its own `.claude/finishing-development.md`; asks for the rules first when a repo has none; ends with `/dev:cleanup` |
| `/dev:cleanup` | Stop what this session left running — background scripts, servers, open ports, containers, compose projects; lists first, stops what you pick |
| `/dev:0-explore` | Expands and grills a rough idea round by round (research, Claude Design canvas, questions in the terminal) until it settles into `plan/<slug>/ticket.md` |
| `/dev:1-design` | Writes `plan/<slug>/plan.md` with folder tree, code structure, flow and full schema, asks you in the terminal; handed to an orchestrator, it draws no canvas and makes nothing only a human would read |
| `/dev:2-implement` | Writes the OpenSpec change, then follows the plan under the guideline until every step is verified; one Opus agent builds when the session is not on Opus |
| `/dev:3-review` | One reviewer with every lens, plus a security reviewer when the change is risky, T0 only, fix / skip in the terminal |
| `/dev:full-dev-cycle` | Design ⏸ → implement → review ⇄ fix until a review finds 0, stops for you after design |
| `/dev:hand-off` | Design → implement → review → fix to the end with no stops; Claude picks every answer itself |
| `/dev:offload-to-localLLM` | The local model (qwen through omp) writes the code; Claude writes the brief and tests and checks every run |
| `/dev:learn-conventions` | File learned coding conventions into the repo's `.claude/rules/` |
| `/dev:sql-db-design` | Rules and checker for every table a plan adds or changes; each schema change is asked until Approved |
| `/dev:code-review` | Review the diff for correctness and quality (logic, readability, reuse, efficiency) |
| `/dev:security-review` | Review for vulnerabilities (injection, secrets, auth gaps, CVEs, data exposure) |
| `/dev:simplify` | Review for over-engineering — what to delete or replace with stdlib |
| `/dev:full-review` | Comprehensive review across every lens in one synthesized report |
| `/dev:investigate` | Answer an open question — cited evidence, ranked hypotheses, refute the leader (read-only) |
| `/dev:create-readme` | Write or rewrite a README — 9 sections, at most 5 benefit-framed features, config table with a Required column |
| `/dev:create-readme-tldr` | A ~30-line README in Thomas's style — Overview, Quick start, Configuration, nothing else |
| `/dev:create-menu` | `make menu` for a repo — a Makefile whose `make help` lists every command, and a Textual menu that runs those lines with steps, a progress bar and a safe Stop |
| `/dev:debt` | Harvest `ponytail:` / TODO / FIXME / HACK markers into a debt ledger |
| `/dev:mockup` | A mockup in `mockup/<slug>/` on mock data, no backend: `simple` is one plain HTML page for the idea, `full` is the real frontend with final UI, motion, and success and failure cases, reused by the product |

#### `hfv:` — Hypothesis-Fix-Verify debugging

| Command | Description |
|---------|-------------|
| `/hfv:full` | Full systematic debugging cycle |
| `/hfv:reproduce` | Prove a trigger that makes the bug happen on demand, before any hypothesis |
| `/hfv:hypothesis` | Deep exploration and hypothesis formation only |
| `/hfv:validate-hypothesis` | Validate hypothesis with parallel sub-agents (code review + online research) |
| `/hfv:fix` | Implement minimal targeted fix for an accepted hypothesis |
| `/hfv:archive` | Archive a verified fix as resolved |

#### `orca:` — Orca worktrees

| Command | Description |
|---------|-------------|
| `/orca:create-worktree-from-here` | New child worktree from this one, on this worktree's branches, with its decision files carried over |
| `/orca:add-child-project` | Add another project, like OM.Robot, as a child worktree of this one |
| `/orca:sync-from-parent` | Merge the parent worktree's branches into this child and carry its newest decision files again |
| `/orca:sync-latest` | Merge origin/dev, or the branch you name, into the worktree's root repo, every submodule and sub-repo, and each Orca child worktree, then record the sub-repos' new heads in the root; never pushes |

#### `homelab:` — homelab checks, read-only on every machine

| Command | Description |
|---------|-------------|
| `/homelab:uptime-check` | Why Uptime Kuma keeps sending Down/Up alerts: outage windows, the proxy logs, then a two-way network test that names where requests get lost; writes `report/<date>-uptime-alerts.md` |
| `/homelab:compromise-check` | Whether a machine was broken into: one read-only probe per machine, open ports, who got answers through the proxy, known holes in public apps; writes `threat/<date>-compromise-check.md` |

### Settings

`settings/` keeps the settings to copy to another machine. Last copied to `ubuntu@192.168.1.205` on 2026-11-29.

- `settings/settings.json` is the part of `~/.claude/settings.json` that works on any machine: model `opus` at `xhigh` effort, auto-compact at 500,000 tokens, auto mode, a year of chat history, and 3 plugins (`microsoft-docs`, `pyright-lsp`, `typescript-lsp`). It leaves out the status line, the hooks and `chrome-devtools-mcp`.
- `settings/CLAUDE.md` is the global `~/.claude/CLAUDE.md`.

Clear after idle is not in the file: Claude Code already does it by default. You come back to a session of 100,000+ tokens after 75 minutes, and the prompt shows "new task? /clear".

Copy to the other machine; `jq` merges the file into its own `settings.json`, so its status line stays:

```bash
scp settings/settings.json settings/CLAUDE.md ubuntu@192.168.1.205:/tmp/
ssh ubuntu@192.168.1.205 'cp ~/.claude/settings.json ~/.claude/settings.json.bak && jq -s ".[0] * .[1]" ~/.claude/settings.json.bak /tmp/settings.json > ~/.claude/settings.json && cp /tmp/CLAUDE.md ~/.claude/CLAUDE.md'
ssh ubuntu@192.168.1.205 'for p in microsoft-docs pyright-lsp typescript-lsp; do ~/.local/bin/claude plugin install $p@claude-plugins-official; done'
ssh ubuntu@192.168.1.205 'sudo apt-get install -y nodejs npm && sudo npm install -g pyright typescript-language-server typescript'
```

The last line installs what the two LSP plugins run: `pyright` and `typescript-language-server`.

## Structure

```
claude-skills/
├── agents/                # dev: agents (implementer, researcher, reviewer)
├── dev-suite/             # Phase prompts the session follows (explorer, designer, convention-learner)
├── hooks/                 # Guard hooks (agent model, build model, phase context, env files, colima size, alembic) + tests/
├── scripts/dev/           # ticket-source, plan-status, review-findings, changes, check-sql-schema, screen-css, chrome-devtools-unlock, session-cleanup, localdb (+ localdb.compose.yml), offload (+ offload-omp.yml, offload-worker-rules.md), menu/ (the make menu template), tests/
├── scripts/orca/          # create_worktree_from_here, add_child_project, sync_from_parent, sync_latest, carry_from_parent, tests/
├── scripts/homelab/       # kuma_outages (Kuma outage windows), compromise-probe.sh (read-only, run over SSH), tests/
├── settings/              # settings.json and CLAUDE.md to copy to another machine
├── skills/                # Skills (/<name>)
│   ├── explore/
│   ├── propose/
│   ├── review/
│   └── stay-in-discussion/
└── commands/              # Slash commands (/<name> or /<group>:<name>)
    ├── commit.md
    ├── show-plan.md
    ├── dev/
    │   ├── development-guideline.md
    │   ├── parallel-development.md
    │   ├── finishing-development.md
    │   ├── cleanup.md
    │   ├── 0-explore.md
    │   ├── 1-design.md
    │   ├── 2-implement.md
    │   ├── 3-review.md
    │   ├── full-dev-cycle.md
    │   ├── hand-off.md
    │   ├── offload-to-localLLM.md
    │   ├── learn-conventions.md
    │   ├── sql-db-design.md
    │   ├── code-review.md
    │   ├── security-review.md
    │   ├── simplify.md
    │   ├── full-review.md
    │   ├── investigate.md
    │   ├── create-readme.md
    │   ├── create-readme-tldr.md
    │   ├── create-menu.md
    │   ├── debt.md
    │   └── help.md
    ├── hfv/
    │   ├── full.md
    │   ├── reproduce.md
    │   ├── hypothesis.md
    │   ├── validate-hypothesis.md
    │   ├── fix.md
    │   └── archive.md
    ├── orca/
    │   ├── create-worktree-from-here.md
    │   ├── add-child-project.md
    │   ├── sync-from-parent.md
    │   └── sync-latest.md
    └── homelab/
        ├── uptime-check.md
        └── compromise-check.md
```
