#!/usr/bin/env python3
"""Create an Orca worktree from this one, as its child, every repo on the new branch started from this one's.

Usage: create_worktree_from_here.py <name> [--from <worktree>] [--dry-run]
  <name>  feat/dealer-request-rrsp or feat-dealer-request-rrsp; every repo's branch is feat/dealer-request-rrsp

1. reads this worktree's branch in the root and in every sub-repo, and stops when the new name is taken
2. pushes the new branch to each sub-repo's origin at this worktree's pushed tip, so Orca's setup hook
   checks it out instead of cutting it from origin/dev
3. orca worktree create from this root branch, as this worktree's child, then runs the repo's setup hook
   itself (Orca would run it in a terminal after create returns, and nobody could wait for it)
4. pushes the root branch, names the Orca card, carries this worktree's newest files and your messages
5. checks every repo's branch, upstream and start, and the Orca link; prints one JSON object
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carry_from_parent import Stop, branch_name, carry, git, orca, submodules  # noqa: E402

SETUP_TIMEOUT = 900  # seconds; the hook clones every sub-repo from Azure DevOps


@dataclass
class Sub:
    path: str  # backend
    parent_branch: str  # feat/dealer-request-round2
    start: str  # origin/feat/dealer-request-round2's commit, where the child's branch starts
    ahead: int  # the parent's commits not on origin yet, which the child does not get
    edited: bool  # the parent has uncommitted edits, which the child does not get


@dataclass
class Facts:
    parent: str
    parent_id: str  # Orca's <repo id>::<path>
    repo_id: str
    repo_path: str  # the repo's main checkout, ORCA_ROOT_PATH for the hook
    setup: str  # the repo's setup hook, as Orca keeps it
    branch: str  # feat/dealer-request-rrsp
    name: str  # feat-dealer-request-rrsp, the Orca workspace and its folder
    parent_branch: str
    root_start: str
    subs: list[Sub] = field(default_factory=list)


def read_facts(parent: Path, name: str) -> Facts:
    """Everything the create needs, read only; Stop when the parent is not ready or the name is taken."""
    shown = orca("worktree", "show", "--worktree", f"path:{parent}")["worktree"]
    repo = orca("repo", "show", "--repo", f"id:{shown['repoId']}")["repo"]
    branch = branch_name(name)
    parent_branch = git(parent, "branch", "--show-current")
    if not parent_branch:
        raise Stop(f"{parent.name} is on no branch, so there is nothing to start from")
    facts = Facts(str(parent), shown["id"], shown["repoId"], repo["path"],
                  ((repo.get("hookSettings") or {}).get("scripts") or {}).get("setup", ""),
                  branch, branch.replace("/", "-"), parent_branch, git(parent, "rev-parse", "HEAD"))
    taken = [where for where, found in [
        ("root, here", git(parent, "show-ref", "--verify", f"refs/heads/{branch}", check=False)),
        ("root, origin", git(parent, "ls-remote", "--heads", "origin", branch)),
        *((f"{path}, origin", git(parent / path, "ls-remote", "--heads", "origin", branch)) for path in submodules(parent)),
    ] if found]
    if taken:
        raise Stop(f"{branch} already exists ({', '.join(taken)}); pick another name")
    for path in submodules(parent):
        repo_dir = parent / path
        sub_branch = git(repo_dir, "branch", "--show-current")
        if not sub_branch:
            raise Stop(f"{path} is on no branch in {parent.name}, so there is nothing to start from")
        git(repo_dir, "fetch", "--quiet", "origin", sub_branch)
        start = git(repo_dir, "rev-parse", "--verify", "--quiet", f"origin/{sub_branch}", check=False)
        if not start:
            raise Stop(f"{path}'s {sub_branch} is not on origin; push it first")
        facts.subs.append(Sub(path, sub_branch, start, int(git(repo_dir, "rev-list", "--count", f"origin/{sub_branch}..HEAD")),
                              bool(git(repo_dir, "status", "--porcelain", "--untracked-files=no"))))
    return facts


def create_command(facts: Facts) -> list[str]:
    return ["orca", "worktree", "create", "--repo", f"id:{facts.repo_id}", "--name", facts.name,
            "--branch", facts.branch, "--base-branch", facts.parent_branch,
            "--parent-worktree", f"path:{facts.parent}", "--setup", "skip", "--json"]


def created_path(reply: str) -> Path:
    """The new worktree's folder from orca worktree create --json."""
    try:
        result = json.loads(reply)["result"]
    except (ValueError, KeyError):
        raise Stop(f"orca worktree create gave no result: {reply[:300]}")
    worktree = result.get("worktree") or result
    path = worktree.get("path") or (worktree.get("git") or {}).get("path")
    if not path:
        raise Stop(f"orca worktree create named no folder: {reply[:300]}")
    return Path(path)


def run_setup(facts: Facts, child: Path) -> None:
    """The repo's own setup hook, with the variables Orca gives it; its output goes to stderr as it runs."""
    if not facts.setup.strip():
        return
    env = {**os.environ, "ORCA_ROOT_PATH": facts.repo_path, "ORCA_WORKTREE_PATH": str(child),
           "ORCA_WORKSPACE_NAME": facts.name}
    try:
        done = subprocess.run(["bash", "-c", facts.setup], cwd=child, env=env, stdout=sys.stderr, stderr=sys.stderr,
                              timeout=SETUP_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Stop(f"the setup hook did not finish in {SETUP_TIMEOUT}s")
    if done.returncode != 0:
        raise Stop(f"the setup hook stopped with exit {done.returncode}; its output is above")


def upstream(repo: Path) -> str:
    return git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}", check=False)


def check(facts: Facts, child: Path) -> list[dict]:
    """One row per repo, plus Orca's link; ok is False when anything differs from what the create meant."""
    rows = []
    for path, start in [(".", facts.root_start), *((sub.path, sub.start) for sub in facts.subs)]:
        repo = child / path
        on, head, tracks = git(repo, "branch", "--show-current", check=False), git(repo, "rev-parse", "HEAD", check=False), upstream(repo)
        rows.append({"repo": "root" if path == "." else path, "branch": on, "tracks": tracks, "start": start[:8],
                     "ok": on == facts.branch and tracks == f"origin/{facts.branch}" and head == start})
    shown = orca("worktree", "show", "--worktree", f"path:{child}")["worktree"]
    rows.append({"repo": "orca", "branch": shown.get("displayName", ""), "tracks": "",
                 "start": f"child of {Path(facts.parent).name}", "ok": shown.get("parentWorktreeId") == facts.parent_id})
    return rows


def notes(facts: Facts) -> list[str]:
    said = []
    for sub in facts.subs:
        if sub.ahead:
            said.append(f"{sub.path}: {Path(facts.parent).name} has {sub.ahead} commit(s) not pushed yet, not carried")
        if sub.edited:
            said.append(f"{sub.path}: {Path(facts.parent).name} has uncommitted edits, not carried")
    return said


def create(parent: Path, name: str, dry_run: bool) -> dict:
    facts = read_facts(parent, name)
    pushes = [["git", "-C", str(parent / sub.path), "push", "--quiet", "origin", f"{sub.start}:refs/heads/{facts.branch}"]
              for sub in facts.subs]
    if dry_run:
        return {"dry_run": True, "facts": asdict(facts), "would_run": [" ".join(command) for command in
                [*pushes, create_command(facts), ["bash", "-c", "<the repo's setup hook>"],
                 ["git", "push", "-u", "origin", facts.branch]]], "notes": notes(facts)}
    done = []
    try:
        for command in pushes:
            git(Path(command[2]), *command[3:])
            done.append(f"pushed {facts.branch} to {Path(command[2]).name}'s origin")
        reply = subprocess.run(create_command(facts), capture_output=True, text=True, timeout=300)
        if reply.returncode != 0:
            raise Stop(f"orca worktree create: {(reply.stderr or reply.stdout).strip()[:300]}")
        child = created_path(reply.stdout)
        done.append(f"created {child}")
        run_setup(facts, child)
        done.append("ran the setup hook")
        git(child, "push", "--quiet", "-u", "origin", facts.branch)
        done.append(f"pushed {facts.branch} to the root's origin")
        orca("worktree", "set", "--worktree", f"path:{child}", "--display-name", facts.branch)
        carried = carry(parent, child, facts.branch)
        done.append("carried the parent's files and your messages")
    except Stop as stop:
        raise Stop(f"{stop} (done so far: {'; '.join(done) or 'nothing'})")
    rows = check(facts, child)
    return {"child": str(child), "branch": facts.branch, "parent": facts.parent, "rows": rows,
            "ok": all(row["ok"] for row in rows), "carried": carried, "notes": notes(facts)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name")
    parser.add_argument("--from", dest="parent", type=Path, default=Path.cwd(), help="the parent, this folder by default")
    parser.add_argument("--dry-run", action="store_true", help="read and print what would run, change nothing")
    args = parser.parse_args(argv)
    try:
        parent = Path(git(args.parent.resolve(), "rev-parse", "--show-toplevel"))
        result = create(parent, args.name, args.dry_run)
    except Stop as stop:
        print(json.dumps({"error": str(stop)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
