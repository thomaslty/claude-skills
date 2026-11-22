#!/usr/bin/env python3
"""Bring a child worktree up to date with its Orca parent, in the root and every sub-repo.

Usage: sync_from_parent.py [--in <child worktree>] [--dry-run]

1. finds the parent from Orca's link, and puts back every carried file the child left as it was carried,
   so the merge never trips on a copy of a file the parent has since committed
2. stops when the child has uncommitted edits of its own, naming them
3. merges the parent's root branch, then each sub-repo's origin/<parent branch>, into the child's branch;
   a conflict aborts that merge and stops, naming the files
4. pushes every repo that moved, then carries the parent's newest files and your messages again
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carry_from_parent import Stop, carry, digest, git, inherit_dir, orca, submodules  # noqa: E402

MERGE_TIMEOUT = 300


def find_parent(child: Path) -> Path:
    shown = orca("worktree", "show", "--worktree", f"path:{child}")["worktree"]
    parent_id = shown.get("parentWorktreeId")
    if not parent_id:
        raise Stop(f"{child.name} has no parent worktree in Orca; link one with orca worktree set --parent-worktree")
    return Path(parent_id.split("::", 1)[-1])


def put_back_carried(child: Path, branch: str, dry_run: bool) -> list[str]:
    """Every carried file still as it was carried goes back to what the child's commit holds, or goes, when untracked."""
    record = inherit_dir(child, branch) / "manifest.json"
    carried = json.loads(record.read_text()) if record.is_file() else {}
    put_back = []
    for path, sha in carried.items():
        target = child / path
        if not target.is_file() or digest(target) != sha:
            continue
        put_back.append(path)
        if dry_run:
            continue
        if git(child, "ls-files", "--error-unmatch", "--", path, check=False):
            git(child, "checkout", "HEAD", "--", path)
        else:
            target.unlink()
    return put_back


def edits(repo: Path) -> list[str]:
    listed = git(repo, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all")
    return [line.split(maxsplit=1)[1] for line in listed.splitlines() if line.strip()]  # " M plan.md" -> plan.md


def merge(repo: Path, ref: str, label: str, dry_run: bool) -> dict:
    """{"repo", "from", "commits"}: how many of ref's commits the child did not have; Stop on a conflict."""
    count = int(git(repo, "rev-list", "--count", f"HEAD..{ref}"))
    if count and not dry_run:
        git(repo, "merge", "--no-edit", "--quiet", ref, check=False, timeout=MERGE_TIMEOUT)
        if git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False):
            conflicts = git(repo, "diff", "--name-only", "--diff-filter=U", check=False).split()
            git(repo, "merge", "--abort", check=False)
            raise Stop(f"{label}: merging {ref} conflicts in {', '.join(conflicts) or 'some files'}; merge aborted")
    return {"repo": label, "from": ref, "commits": count}


def sync(child: Path, dry_run: bool) -> dict:
    parent = find_parent(child)
    branch = git(child, "branch", "--show-current")
    put_back = put_back_carried(child, branch, dry_run)
    repos = [(child, "root", git(parent, "branch", "--show-current"))]
    for path in submodules(child):
        git(child / path, "fetch", "--quiet", "origin")
        repos.append((child / path, path, f"origin/{git(parent / path, 'branch', '--show-current')}"))
    # a dry run puts nothing back, so the files it would put back do not count as your edits
    dirty = {label: [path for path in edits(repo) if label != "root" or path not in put_back] for repo, label, _ in repos}
    if any(dirty.values()):
        said = "; ".join(f"{label}: {', '.join(files[:5])}" for label, files in dirty.items() if files)
        raise Stop(f"commit or drop your edits first ({said})")
    rows = [merge(repo, ref, label, dry_run) for repo, label, ref in repos]
    for (repo, _, _), row in zip(repos, rows):
        if row["commits"] and not dry_run:
            git(repo, "push", "--quiet")
    carried = carry(parent, child, branch, dry_run)
    return {"child": str(child), "parent": str(parent), "rows": rows, "put_back": put_back, "carried": carried,
            "dry_run": dry_run}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--in", dest="child", type=Path, default=Path.cwd(), help="the child, this folder by default")
    parser.add_argument("--dry-run", action="store_true", help="read and print what would merge, change nothing")
    args = parser.parse_args(argv)
    try:
        child = Path(git(args.child.resolve(), "rev-parse", "--show-toplevel"))
        print(json.dumps(sync(child, args.dry_run), indent=2))
    except Stop as stop:
        print(json.dumps({"error": str(stop)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
