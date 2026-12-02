#!/usr/bin/env python3
"""Merge a branch, origin/dev by default, into this worktree's root, its sub-repos and its Orca child worktrees.

Usage: sync.py [<branch>]

1. finds the worktree's root, also from inside a submodule, its sub-repos (each checked-out submodule, and each
   folder right under the root with its own .git), and its Orca child worktrees, each with its own sub-repos
2. fetches the branch in each repo: `dev` or `feat/x` means origin/dev or origin/feat/x
3. stops before any merge when one of those repos has uncommitted edits, naming them
4. merges the branch into each sub-repo's current branch, then into the root's; a repo on no branch, or with no
   such branch, is skipped and named; it never switches a branch and never pushes
5. a root conflict on a sub-repo's recorded commit takes the sub-repo's merged head; any other conflict stops,
   with the merge left in place to resolve
6. records each sub-repo's new head in its root with one commit, when the commit the root records is behind it
Prints JSON.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orca"))
from carry_from_parent import Stop, git, orca, submodules  # noqa: E402

TIMEOUT = 300  # seconds for one fetch or merge; a fetch from Azure DevOps is the slowest


def root_of(folder: Path) -> Path:
    top = Path(git(folder, "rev-parse", "--show-toplevel"))
    above = git(top, "rev-parse", "--show-superproject-working-tree", check=False)
    return Path(above) if above else top


def sub_repos(root: Path) -> tuple[list[str], list[str]]:
    """(checked-out submodules, other folders right under the root with their own .git)."""
    listed = submodules(root)
    linked = [path for path in listed if (root / path / ".git").exists()]
    nested = [p.name for p in sorted(root.iterdir()) if p.is_dir() and (p / ".git").exists() and p.name not in listed]
    return linked, nested


def children(worktree: Path, notes: list[str]) -> list[Path]:
    if not shutil.which("orca"):
        return []
    try:
        shown = orca("worktree", "show", "--worktree", f"path:{worktree}")["worktree"]
    except Stop as stop:
        notes.append(f"{worktree}: child worktrees not looked for, {stop}")
        return []
    return [Path(link.split("::", 1)[-1]) for link in shown.get("childWorktreeIds") or []]


def remote_branch(repo: Path, branch: str) -> str:
    """origin/dev stays origin/dev; dev, or feat/x in a repo with no remote called feat, becomes origin/dev or origin/feat/x."""
    remote = branch.split("/", 1)[0]
    if "/" not in branch or remote not in git(repo, "remote").split():
        remote, branch = "origin", f"origin/{branch}"
    git(repo, "fetch", "--quiet", remote, timeout=TIMEOUT)
    return branch


def edits(repo: Path) -> list[str]:
    listed = git(repo, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all")
    return [line.split(maxsplit=1)[1] for line in listed.splitlines() if line.strip()]  # " M plan.md" -> plan.md


def merge(repo: Path, ref: str, links: list[str]) -> int:
    """How many of ref's commits the branch lacked, now merged; Stop on a conflict it cannot settle."""
    count = int(git(repo, "rev-list", "--count", f"HEAD..{ref}"))
    if not count:
        return 0
    try:
        done = subprocess.run(["git", "-C", str(repo), "merge", "--no-edit", "--quiet", ref],
                              capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Stop(f"{repo}: git merge {ref} did not finish in {TIMEOUT}s")
    if git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False):
        conflicts = [p for p in git(repo, "diff", "--name-only", "-z", "--diff-filter=U").split("\0") if p]
        settled = [p for p in conflicts if p in links]
        if settled:
            git(repo, "add", "--", *settled)  # a sub-repo's recorded commit takes its merged head
        left = [p for p in conflicts if p not in links]
        if left:
            raise Stop(f"{repo}: merging {ref} conflicts in {', '.join(left)}; the merge is left in place")
        git(repo, "commit", "--no-edit", "--quiet")
    elif done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Stop(f"{repo}: git merge {ref}: {said[-1] if said else f'exit {done.returncode}'}")
    return count


def record(root: Path, ref: str, links: list[str], notes: list[str]) -> dict | None:
    """One root commit with each sub-repo's head, where the commit the root records is behind it."""
    moved = []
    for path in links:
        head = git(root / path, "rev-parse", "HEAD")
        recorded = git(root, "rev-parse", f"HEAD:{path}", check=False)
        if head == recorded:
            continue
        if git(root / path, "rev-list", "--count", f"{head}..{recorded}", check=False) == "0":
            moved.append((path, head))
        else:
            notes.append(f"{root}: the root records {path} at {recorded[:9]}, which {path} at {head[:9]} does not hold")
    if not moved:
        return None
    branch = git(root, "branch", "--show-current")
    subject = f"Merge {ref} into {branch}: " + ", ".join(f"{path} at {head[:9]}" for path, head in moved)
    git(root, "commit", "--quiet", "-m", subject, "--", *[path for path, _ in moved])
    return {"worktree": str(root), "commit": git(root, "rev-parse", "--short=9", "HEAD"), "subject": subject}


def sync(start: Path, branch: str) -> dict:
    notes: list[str] = []
    worktrees: list[tuple[Path, list[str], list[tuple[Path, dict]]]] = []
    todo = [root_of(start)]
    while todo:
        root = todo.pop(0)
        if any(root == seen for seen, _, _ in worktrees):
            continue
        if not root.is_dir():
            notes.append(f"{root}: the child worktree's folder is gone")
            continue
        links, nested = sub_repos(root)
        repos = []
        for path in links + nested + [""]:  # the sub-repos first, the root last
            repo = root / path if path else root
            row = {"worktree": str(root), "repo": path or "root", "branch": git(repo, "branch", "--show-current"),
                   "from": remote_branch(repo, branch), "commits": 0, "result": ""}
            if not row["branch"]:
                row["result"] = "skipped: on no branch"
            elif not git(repo, "rev-parse", "-q", "--verify", f"{row['from']}^{{commit}}", check=False):
                row["result"] = "skipped: no such branch"
            repos.append((repo, row))
        worktrees.append((root, links, repos))
        todo += children(root, notes)
    dirty = {str(repo): files for _, _, repos in worktrees for repo, _ in repos if (files := edits(repo))}
    if dirty:
        raise Stop("commit or drop these edits first: " + "; ".join(f"{repo}: {', '.join(files[:5])}"
                                                                   for repo, files in dirty.items()))
    rows, recorded = [], []
    for root, links, repos in worktrees:
        for repo, row in repos:
            if not row["result"]:
                row["commits"] = merge(repo, row["from"], links if repo == root else [])
                row["result"] = "merged" if row["commits"] else "up to date"
            rows.append(row)
        root_row = repos[-1][1]
        if root_row["branch"] and (done := record(root, root_row["from"], links, notes)):
            recorded.append(done)
    return {"rows": rows, "recorded": recorded, "notes": notes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("branch", nargs="?", default="origin/dev", help="origin/dev by default")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(sync(Path.cwd(), args.branch), indent=2))
    except Stop as stop:
        print(json.dumps({"error": str(stop)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
