---
name: sync-latest
description: "Merge a branch, origin/dev by default, into this worktree: the root repo, every submodule and sub-repo, and every Orca child worktree with its own sub-repos, then record the sub-repos' new heads in the root with one commit. Never pushes, never switches a branch. Triggers on /orca:sync-latest, 'merge latest dev into all the repos', 'sync this worktree with dev', 'merge origin/dev into everything'."
argument-hint: "[branch, origin/dev by default]"
---

# Sync latest

Everything goes through `~/.claude/scripts/orca/sync_latest.py`. Running this command is your go-ahead for its merges into the branch each repo is on, and for the one commit per root that records its sub-repos' new heads. It never pushes, never switches a branch, never stashes.

## 1. Run

```bash
python3 ~/.claude/scripts/orca/sync_latest.py $ARGUMENTS
```

- run it from the worktree's root, with a 10 minute timeout
- no argument means `origin/dev`; `dev` or `feat/x` means `origin/dev` or `origin/feat/x`
- it merges each sub-repo first, then the root, then each Orca child worktree the same way

## 2. When it stops

`error` in the JSON → show it in one line, then:

- uncommitted edits → name the files and stop; never commit, stash or drop them yourself
- a conflict → the merge is left in place. Resolve each file by reading what both sides changed in their commits; when that does not say which side wins, show the conflict and ask. Then `git commit --no-edit` in that repo and run step 1 again: what merged already shows 0 new commits.

## 3. Show

One table from `rows`, the worktree as its last two folders, like `Omega.SDK/feat-x`:

| Worktree | Repo | Branch | From | New commits | Result |
|---|---|---|---|---|---|

- then one line per `recorded`: its commit and subject
- then one line per `notes`
