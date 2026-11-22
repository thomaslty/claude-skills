---
name: create-worktree-from-here
description: "Create a new Orca worktree from this one, as its child: the root and every sub-repo (backend, frontend) on the new branch, started from this worktree's branches instead of origin/dev, set up, pushed, linked in Orca, with this worktree's uncommitted decision files and your typed messages carried over. Triggers on /orca:create-worktree-from-here, 'create a worktree from here', 'branch a child worktree off this one'."
argument-hint: "<name, like feat/dealer-request-rrsp> [--dry-run]"
---

# Create a worktree from here

Everything goes through `~/.claude/scripts/orca/create_worktree_from_here.py`. You run it and show what it prints, nothing else; it does every git and orca call itself, so the result is the same every time.

## 1. Run

`$ARGUMENTS` empty → ask for the name in one line and stop.

```bash
python3 ~/.claude/scripts/orca/create_worktree_from_here.py $ARGUMENTS
```

- run it from this worktree's root, with a 20 minute timeout: the setup hook clones every sub-repo
- the hook's output streams to stderr while it runs; the JSON on stdout is the result
- `error` in the JSON → show it in one line and stop; it says what was already done, like a branch already pushed

## 2. Show

`--dry-run` → show `would_run` as a code block and `notes` as one line each, then stop.

Otherwise one table from `rows`:

| Repo | Branch | Tracks | Started at | OK |
|---|---|---|---|---|

- `ok: false` on a row → say in one sentence what differs, like "backend is on feat/dealer-request-rrsp but tracks nothing"
- each `notes` line as it is, like "backend: feat-dealer-request-round2 has 1 commit(s) not pushed yet, not carried"
- then one line on what was carried: the count of `carried.files` by action, and `carried.chat.path` with its message count

## 3. Next

One line each, nothing more:

- the new worktree's folder, from `child`
- the stack's ports pick themselves on its first `make up`, so it runs beside this worktree's stack
- `/orca:sync-from-parent` in the new worktree brings this worktree's later commits and decisions over
