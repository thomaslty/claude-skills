---
name: help
description: "Quick-reference card for the dev: skill namespace — the development lifecycle skills and the review tiers. One-shot display, not a persistent mode. Triggers on /dev:help, 'dev help', 'what dev commands', 'how do I use the dev skills'."
---

# dev: Help

Display this reference card when invoked. One-shot — do NOT change mode or persist anything.

## Lifecycle

| Command | What it does |
|---|---|
| `/dev:development-guideline` | The methodology: propose → apply → archive, TDD, VDD, visual confirm |
| `/dev:parallel-development` | Multiple proposals: a worktree each, built in this session one at a time, then merged |
| `/dev:finishing-development` | Archive, then land each repo by its `.claude/finishing-development.md` (asks first when missing), then `/dev:cleanup` |
| `/dev:cleanup` | Stop what this session left running: scripts, servers, ports, containers |
| `/dev:sync [branch]` | Merge origin/dev, or the branch named, into the root, every sub-repo and each child worktree |

## Autonomous cycle

Every phase runs in this session, apart from the build and its fixes when this session is not on Opus: one `dev-implementer` agent on Opus does them. Only the research topics, the reviewers and that agent are agents. You answer explore's and design's questions and review's findings here in the terminal; no HTML pages.

| Command | What it does |
|---|---|
| `/dev:0-explore` | Grill a rough idea into a ticket: research, canvas, questions per round in the terminal |
| `/dev:1-design` | Plan in `plan/<slug>/plan.md`, questions asked in the terminal |
| `/dev:sql-db-design [plan]` | Table rules and checker; every schema change waits for your yes |
| `/dev:2-implement` | Follow the plan until every step is verified |
| `/dev:3-review` | 1 reviewer, a security pass when risky, T0 only, fix / skip in the terminal |
| `/dev:full-dev-cycle [ticket]` | Design ⏸ → implement → review ⇄ fix, until a review finds 0 |
| `/dev:offload-to-localLLM` | qwen writes the code, Claude checks it; alone or next to the others |

`[ticket]` is a Jira URL/key, a Notion URL, or plain text. Leave it empty in a worktree Orca made from a Jira ticket. ⏸ = it stops and waits for you; the build never starts until you say go.
| `/dev:learn-conventions` | Update `.claude/rules/` |

## Review

Each review tier defaults to the **diff/staged/PR**. Pass `--repo` (or a path) to run over the **whole project** (audit mode). All four report first and apply fixes only on approval.

| Command | Leads with | Covers |
|---|---|---|
| `/dev:simplify` | deletion | over-engineering; guards correctness/security/efficiency |
| `/dev:code-review` | correctness | correctness, quality, reuse, efficiency, conventions |
| `/dev:security-review` | vulnerabilities | injection, secrets, auth, CVEs, data exposure |
| `/dev:full-review` | everything | all seven aspects, one synthesized report |

## Investigate

| Command | What it does |
|---|---|
| `/dev:investigate` | Answer an open question: cited evidence → ranked hypotheses → refute the leader (read-only) |

## Docs

| Command | What it does |
|---|---|
| `/dev:create-readme` | Write or rewrite a README: 9 sections, ≤5 benefit-framed features, config table |
| `/dev:create-readme-tldr` | A ~30-line README in Thomas's style: Overview, Quick start, Configuration |

## Scaffold

| Command | What it does |
|---|---|
| `/dev:create-menu` | `make menu`: a Makefile that lists every command, and a terminal menu that runs them |
| `/dev:mockup <simple\|full>` | A mockup in `mockup/<slug>/`: simple = one plain HTML page, full = the real frontend on mock data |

## Debt

| Command | What it does |
|---|---|
| `/dev:debt` | Harvest `ponytail:` + TODO/FIXME/HACK markers into a ledger (whole project, read-only) |

## Notes

- `/dev:code-review` and `/dev:security-review` are the `dev:` multi-agent, apply-on-approval variants — distinct from the harness `/code-review` and `/security-review`.
- `/dev:investigate` never fixes anything. When it lands a verdict, hand off to `hfv:fix` or `propose`.
- The review floor is never crossed: validation, error handling, security, and accessibility are never simplified away.

---
_Review tiers adapted in part from [ponytail](https://github.com/DietrichGebert/ponytail) (MIT)._
