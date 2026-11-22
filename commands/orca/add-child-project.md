---
name: add-child-project
description: "Add an external project, like OM.Robot, as a child Orca worktree of this one: on this worktree's branch, started from the project's newest origin/dev, set up, pushed and linked in Orca, or the checkout already on that branch reused. Triggers on /orca:add-child-project, 'add OM.Robot as a child worktree', 'add another repo to this worktree'."
argument-hint: "<project, like OM.Robot or ~/Desktop/toogood/git/ai/OM.Robot> [--branch <name>] [--base <ref>] [--dry-run]"
---

# Add a child project

Everything goes through `~/.claude/scripts/orca/add_child_project.py`. You run it and show what it prints, nothing else; it does every git and orca call itself, so the result is the same every time.

## 1. Run

`$ARGUMENTS` empty → ask for the project in one line and stop.

```bash
python3 ~/.claude/scripts/orca/add_child_project.py $ARGUMENTS
```

- run it from this worktree's root, with a 10 minute timeout: it fetches the project's origin and runs its setup hook
- the branch is this worktree's branch unless you pass `--branch`, like feat/import-asset-class
- the base is `origin/dev`, or origin's default branch when there is no dev, unless you pass `--base`
- the hook's output streams to stderr while it runs; the JSON on stdout is the result
- `error` in the JSON → show it in one line and stop; it says what was already done, like a worktree already created

## 2. Show

`--dry-run` → show `would_run` as a code block and `notes` as one line each, then stop.

Otherwise one table:

| Repo | Worktree | Branch | Base | Tracks | Action |
|---|---|---|---|---|---|

- Base is `base` plus the first 8 characters of `base_sha`, like `origin/dev 3f2a91c0`
- `ok: false` → say in one sentence what differs, from `notes`
- each `notes` line as it is, like "feat-import-asset-class is 2 commit(s) behind origin/dev; merging them is yours"

## 3. Next

One line each, nothing more:

- the ticket you work from, like `plan/<slug>/ticket.md`, exists → add `repos_row` under its `## Repos` table yourself, the script never edits it
- no `## Repos` in that ticket yet → add the heading and the `| Repo | Worktree | Branch |` header above the row
- the worktree's folder, from `path`; later Orca calls name it `path:<path>`
- you work in that folder for this project's changes, never in its main clone
