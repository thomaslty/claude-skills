---
name: sync-from-parent
description: "Bring this child worktree up to date with its Orca parent: merge the parent's root branch and each sub-repo's parent branch into this worktree's branches, push them, then carry the parent's newest uncommitted decision files and your typed messages again. Run it in the child. Triggers on /orca:sync-from-parent, 'sync from the parent worktree', 'pull the parent's latest decisions'."
argument-hint: "[--dry-run]"
---

# Sync from parent

Everything goes through `~/.claude/scripts/orca/sync_from_parent.py`, run in the child. You run it and show what it prints; it merges and pushes itself, so the result is the same every time. Running this command is your go-ahead for those merges, from the parent into this worktree's own branches only.

## 1. Run

```bash
python3 ~/.claude/scripts/orca/sync_from_parent.py $ARGUMENTS
```

- run it from the child's root, with a 10 minute timeout
- `error` in the JSON → show it in one line and stop; a conflict leaves nothing half merged, the script aborts it

## 2. Show

One table from `rows`:

| Repo | Merged from | New commits |
|---|---|---|

- then one line on `put_back`: the carried files it put back before the merge, because the parent's commits now bring them
- then one line on what was carried again: the count of `carried.files` by action, and `carried.chat.path` with its message count
- a file carried as `kept yours` → name it, since the parent's newer copy did not replace your edit
