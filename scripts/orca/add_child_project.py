#!/usr/bin/env python3
"""Add an external project, like OM.Robot, as a child Orca worktree of this one, on this worktree's branch.

Usage: add_child_project.py <project> [--branch <name>] [--base <ref>] [--from <worktree>] [--dry-run]
  <project>  an Orca repo name or the path to its clone, like OM.Robot or ~/Desktop/toogood/git/ai/OM.Robot

1. finds the project in Orca by name or path; a clone Orca does not know yet gets orca repo add
2. stops when the project is this worktree's own repo or one of its submodules, which
   create_worktree_from_here.py already covers
3. fetches the project's origin, so the base, origin/dev or else origin's default branch, is the newest
4. reuses a checkout of the project already on the branch and moves nothing; stops when the branch exists
   with no checkout on it, because Orca refuses a branch that is taken
5. otherwise orca worktree create from the base, as this worktree's child, runs the project's setup hook,
   pushes the branch with upstream and names the Orca card
6. prints one JSON object, with the row for the ticket's `## Repos`
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carry_from_parent import Stop, git, orca  # noqa: E402
from create_worktree_from_here import created_path, run_setup, upstream  # noqa: E402

REMOTE = "origin"
FETCH_TIMEOUT = 300  # seconds; a fetch from Azure DevOps of a repo with many branches


@dataclass
class Facts:
    parent: str
    parent_id: str  # Orca's <repo id>::<path>
    repo: str  # OM.Robot, Orca's name for the project
    repo_id: str  # "" when Orca does not know the clone yet
    repo_path: str  # the project's main clone, ORCA_ROOT_PATH for the hook
    setup: str  # the project's setup hook, as Orca keeps it
    branch: str  # feat/import-asset-class
    name: str  # feat-import-asset-class, the Orca workspace and its folder
    base: str  # origin/dev
    base_sha: str


def repo_key(url: str) -> str:
    """git@ssh.dev.azure.com:v3/toogood/AI/OM.Robot or https://.../_git/OM.Robot.git -> om.robot, to compare remotes."""
    return url.strip().rstrip("/").removesuffix(".git").replace(":", "/").rsplit("/", 1)[-1].lower()


def clone_of(path: Path) -> Path:
    """The main clone a folder belongs to, also when the folder is one of its worktrees."""
    common = Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    return common.parent if common.name == ".git" else Path(git(path, "rev-parse", "--show-toplevel"))


def find_repo(project: str) -> tuple[dict | None, Path]:
    """(Orca's repo or None, the main clone) for a name like OM.Robot or a path to the clone."""
    repos = orca("repo", "list")["repos"]
    given = Path(project).expanduser()
    if given.is_dir():
        clone = clone_of(given.resolve())
        return next((repo for repo in repos if Path(repo["path"]).resolve() == clone), None), clone
    named = [repo for repo in repos if repo.get("displayName") == project] or \
            [repo for repo in repos if repo.get("displayName", "").lower() == project.lower()]
    if not named:
        raise Stop(f"Orca has no repo named {project}; pass the path to its clone, like ~/Desktop/toogood/git/ai/{project}")
    return named[0], Path(named[0]["path"])


def refuse_family(parent: Path, clone: Path) -> None:
    """Stop when the project is the parent's own repo or one of the parent's submodules."""
    url = git(clone, "remote", "get-url", REMOTE, check=False)
    if not url:
        raise Stop(f"{clone.name} has no {REMOTE} remote to start from")
    if repo_key(url) == repo_key(git(parent, "remote", "get-url", REMOTE, check=False)):
        raise Stop(f"{clone.name} is this worktree's own repo; /orca:create-worktree-from-here makes a child of it")
    listed = git(parent, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.url$", check=False) \
        if (parent / ".gitmodules").is_file() else ""
    for line in listed.splitlines():  # submodule.backend.url git@ssh.dev.azure.com:v3/toogood/AI/Omega.Next.Api
        key, _, sub_url = line.partition(" ")
        if repo_key(sub_url) == repo_key(url):
            sub = key.removeprefix("submodule.").removesuffix(".url")
            raise Stop(f"{clone.name} is this worktree's {sub} submodule, already here on its branch; "
                       "/orca:create-worktree-from-here covers it")


def resolve_base(clone: Path, base: str | None) -> str:
    """The ref to start from, after the fetch: --base, else origin/dev, else origin's default branch."""
    if base:
        for ref in [base] if base.startswith(f"{REMOTE}/") else [f"{REMOTE}/{base}", base]:
            if git(clone, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False):
                return ref
        raise Stop(f"{base} is not in {clone.name}, not even on {REMOTE}")
    if git(clone, "rev-parse", "--verify", "--quiet", f"refs/remotes/{REMOTE}/dev", check=False):
        return f"{REMOTE}/dev"
    for line in git(clone, "ls-remote", "--symref", REMOTE, "HEAD").splitlines():  # ref: refs/heads/main\tHEAD
        if line.startswith("ref: refs/heads/"):
            return f"{REMOTE}/" + line.split()[1].removeprefix("refs/heads/")
    raise Stop(f"{clone.name}'s {REMOTE} has no dev branch and names no default branch; pass --base")


def checkout_on(clone: Path, repo_id: str, branch: str) -> tuple[str, bool]:
    """(folder, is Orca's) of a checkout of the project already on branch, or ("", False)."""
    if repo_id:
        for worktree in orca("worktree", "list", "--repo", f"id:{repo_id}")["worktrees"]:
            if worktree.get("branch", "").removeprefix("refs/heads/") == branch:
                return worktree["path"], True
    folder = ""
    for line in git(clone, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            folder = line.removeprefix("worktree ")
        elif line == f"branch refs/heads/{branch}":
            return folder, False
    return "", False


def read_facts(parent: Path, project: str, branch: str | None, base: str | None) -> tuple[Facts, dict | None]:
    """Everything the add needs; the fetch is its only write, and it moves no checkout."""
    shown = orca("worktree", "show", "--worktree", f"path:{parent}")["worktree"]
    branch = branch or git(parent, "branch", "--show-current")
    if not branch:
        raise Stop(f"{parent.name} is on no branch; pass --branch")
    repo, clone = find_repo(project)
    refuse_family(parent, clone)
    git(clone, "fetch", "--quiet", "--prune", REMOTE, timeout=FETCH_TIMEOUT)
    ref = resolve_base(clone, base)
    facts = Facts(str(parent), shown["id"], (repo or {}).get("displayName") or clone.name, (repo or {}).get("id", ""),
                  str(clone), (((repo or {}).get("hookSettings") or {}).get("scripts") or {}).get("setup", ""),
                  branch, branch.replace("/", "-"), ref, git(clone, "rev-parse", f"{ref}^{{commit}}"))
    return facts, repo


def repos_row(facts: Facts, path: str) -> str:
    return f"| {facts.repo} | {path} | {facts.branch} |"


def reuse(facts: Facts, path: str, orca_owned: bool, dry_run: bool) -> dict:
    """The answer for a checkout already on the branch; nothing is moved, fetched into it or pushed."""
    notes = []
    behind = int(git(Path(path), "rev-list", "--count", f"HEAD..{facts.base}", check=False) or 0)
    if behind:
        notes.append(f"{Path(path).name} is {behind} commit(s) behind {facts.base}; merging them is yours")
    if not orca_owned:
        notes.append(f"{path} was not made by Orca, so Orca shows it under no parent")
    return {"repo": facts.repo, "path": path, "branch": facts.branch, "base": facts.base, "base_sha": facts.base_sha,
            "tracks": upstream(Path(path)), "action": "reused", "parent": facts.parent, "dry_run": dry_run,
            "would_run": [], "ok": True, "notes": notes, "repos_row": repos_row(facts, path)}


def create_command(facts: Facts) -> list[str]:
    return ["orca", "worktree", "create", "--repo", f"id:{facts.repo_id or '<the id orca repo add gives>'}",
            "--name", facts.name, "--branch", facts.branch, "--base-branch", facts.base,
            "--parent-worktree", f"id:{facts.parent_id}", "--setup", "skip", "--json"]


def check(facts: Facts, child: Path) -> list[str]:
    """What differs from what the create meant, one line each; empty when it all holds."""
    differs = []
    on = git(child, "branch", "--show-current", check=False)
    if on != facts.branch:
        differs.append(f"{child.name} is on {on or 'no branch'}, not {facts.branch}")
    if git(child, "rev-parse", "HEAD", check=False) != facts.base_sha:
        differs.append(f"{child.name} did not start at {facts.base} {facts.base_sha[:8]}")
    if upstream(child) != f"{REMOTE}/{facts.branch}":
        differs.append(f"{facts.branch} tracks {upstream(child) or 'nothing'}, not {REMOTE}/{facts.branch}")
    shown = orca("worktree", "show", "--worktree", f"path:{child}")["worktree"]
    if shown.get("parentWorktreeId") != facts.parent_id:
        differs.append(f"Orca does not show {child.name} as a child of {Path(facts.parent).name}")
    return differs


def add(parent: Path, project: str, branch: str | None, base: str | None, dry_run: bool) -> dict:
    facts, repo = read_facts(parent, project, branch, base)
    path, orca_owned = checkout_on(Path(facts.repo_path), facts.repo_id, facts.branch)
    if path:
        return reuse(facts, path, orca_owned, dry_run)
    taken = [where for where, found in [
        ("locally", git(Path(facts.repo_path), "show-ref", "--verify", f"refs/heads/{facts.branch}", check=False)),
        (f"on {REMOTE}", git(Path(facts.repo_path), "rev-parse", "--verify", "--quiet",
                             f"refs/remotes/{REMOTE}/{facts.branch}", check=False)),
    ] if found]
    if taken:
        raise Stop(f"{facts.repo}'s {facts.branch} already exists ({', '.join(taken)}) with no checkout on it, and Orca "
                   "refuses a taken branch; give it a worktree with git worktree add to have it reused, or pass --branch")
    if dry_run:
        # Orca puts a worktree in <its workspaces folder>/<repo>/<name>, the way it put the parent's
        expected = Path(facts.parent).parent.parent / facts.repo / facts.name
        would_run = [*([] if repo else [f"orca repo add --path {facts.repo_path} --json"]),
                     " ".join(create_command(facts)),
                     *(["bash -c <the project's setup hook>"] if facts.setup.strip() else []),
                     f"git -C {expected} push --quiet -u {REMOTE} {facts.branch}",
                     f"orca worktree set --worktree path:{expected} --display-name {facts.branch} --json"]
        return {"repo": facts.repo, "path": str(expected), "branch": facts.branch, "base": facts.base,
                "base_sha": facts.base_sha, "tracks": "", "action": "would create", "parent": facts.parent,
                "dry_run": True, "would_run": would_run, "ok": True,
                "notes": ["path is where Orca is expected to put it; Orca names the real folder on create"],
                "repos_row": repos_row(facts, str(expected))}
    done = []
    try:
        if not repo:
            added = orca("repo", "add", "--path", facts.repo_path)
            repo = added.get("repo") or added
            facts.repo_id, facts.repo = repo["id"], repo.get("displayName") or facts.repo
            done.append(f"added {facts.repo_path} to Orca")
        reply = subprocess.run(create_command(facts), capture_output=True, text=True, timeout=300)
        if reply.returncode != 0:
            raise Stop(f"orca worktree create: {(reply.stderr or reply.stdout).strip()[:300]}")
        child = created_path(reply.stdout)
        done.append(f"created {child}")
        run_setup(facts, child)
        done.append("ran the setup hook")
        git(child, "push", "--quiet", "-u", REMOTE, facts.branch)
        done.append(f"pushed {facts.branch} to {facts.repo}'s {REMOTE}")
        orca("worktree", "set", "--worktree", f"path:{child}", "--display-name", facts.branch)
    except Stop as stop:
        raise Stop(f"{stop} (done so far: {'; '.join(done) or 'nothing'})")
    facts.base_sha = git(Path(facts.repo_path), "rev-parse", f"{facts.base}^{{commit}}")  # Orca may refresh the base
    differs = check(facts, child)
    return {"repo": facts.repo, "path": str(child), "branch": facts.branch, "base": facts.base,
            "base_sha": facts.base_sha, "tracks": upstream(child), "action": "created", "parent": facts.parent,
            "dry_run": False, "would_run": [], "ok": not differs, "notes": differs, "repos_row": repos_row(facts, str(child))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", help="an Orca repo name or the path to its clone, like OM.Robot")
    parser.add_argument("--branch", help="the child's branch, this worktree's branch by default")
    parser.add_argument("--base", help="the ref to start from, origin/dev or else origin's default branch by default")
    parser.add_argument("--from", dest="parent", type=Path, default=Path.cwd(), help="the parent, this folder by default")
    parser.add_argument("--dry-run", action="store_true", help="fetch, read and print what would run, change nothing else")
    args = parser.parse_args(argv)
    try:
        parent = Path(git(args.parent.resolve(), "rev-parse", "--show-toplevel"))
        result = add(parent, args.project, args.branch, args.base, args.dry_run)
    except Stop as stop:
        print(json.dumps({"error": str(stop)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
