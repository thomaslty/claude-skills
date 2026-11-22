"""add_child_project on the made-up family in conftest.py plus an external project, like OM.Robot: a bare origin
with main and dev, and a clone on main whose origin/dev is one commit stale. A fake `orca` that knows several repos
does what Orca does with git worktree add, and refuses a taken branch the way Orca does."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import add_child_project as add_module
from carry_from_parent import Stop
from conftest import commit, sh

FAKE_ORCA = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
state_file = Path(os.environ["ORCA_PROJECT_STATE"])
state = json.loads(state_file.read_text())
args = sys.argv[1:]
def flag(name):
    return args[args.index(name) + 1] if name in args else None
def save():
    state_file.write_text(json.dumps(state))
def reply(result):
    print(json.dumps({"ok": True, "result": result}))
def repo(selector):
    return next(r for r in state["repos"] if r["id"] == selector.removeprefix("id:"))
def folder(selector):
    return str(Path(selector.removeprefix("path:").removeprefix("id:").split("::", 1)[-1]).resolve())
def worktree(path):
    owner = state["owners"].get(path, state["parent_repo"])
    branch = subprocess.run(["git", "-C", path, "symbolic-ref", "-q", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"id": f"{owner}::{path}", "repoId": owner, "path": path, "branch": branch,
            "displayName": state["names"].get(path, ""), "parentWorktreeId": state["parents"].get(path)}
if args[:2] == ["worktree", "show"]:
    reply({"worktree": worktree(folder(flag("--worktree")))})
elif args[:2] == ["repo", "list"]:
    reply({"repos": state["repos"]})
elif args[:2] == ["repo", "add"]:
    path = str(Path(flag("--path")).resolve())
    added = {"id": f"repo{len(state['repos']) + 1}", "path": path, "displayName": Path(path).name,
             "hookSettings": {"scripts": {"setup": ""}}}
    state["repos"].append(added)
    state["owners"][path] = added["id"]
    save()
    reply({"repo": added})
elif args[:2] == ["worktree", "list"]:
    known = repo(flag("--repo"))
    paths = [p for p, owner in state["owners"].items() if owner == known["id"]]
    reply({"worktrees": [worktree(p) for p in paths], "totalCount": len(paths), "truncated": False})
elif args[:2] == ["worktree", "create"]:
    known, branch = repo(flag("--repo")), flag("--branch")
    for ref, where in ((f"refs/heads/{branch}", "locally"), (f"refs/remotes/origin/{branch}", "on a remote")):
        if subprocess.run(["git", "-C", known["path"], "show-ref", "--verify", "--quiet", ref]).returncode == 0:
            sys.exit(f'Branch "{branch}" already exists {where}. Pick a different branch name.')
    path = Path(state["workspaces"]) / known["displayName"] / flag("--name")
    subprocess.run(["git", "-C", known["path"], "worktree", "add", "--quiet", "--no-track", "-b", branch, str(path),
                    flag("--base-branch")], check=True)
    path = str(path.resolve())
    state["owners"][path] = known["id"]
    state["parents"][path] = flag("--parent-worktree").removeprefix("id:")
    save()
    reply({"worktree": worktree(path)})
elif args[:2] == ["worktree", "set"]:
    state["names"][folder(flag("--worktree"))] = flag("--display-name")
    save()
    reply({"worktree": {}})
else:
    sys.exit(f"fake orca does not know {args}")
'''


@pytest.fixture
def project(family, monkeypatch):
    tmp = family["tmp"].resolve()
    origin, seed, clone = family["origin"] / "robot.git", tmp / "seed" / "robot", tmp / "git" / "OM.Robot"
    sh(tmp, "git", "init", "-q", "--bare", str(origin))
    sh(tmp, "git", "clone", "-q", str(origin), str(seed))
    commit(seed, "robot.py", "main\n", "main")
    sh(seed, "git", "push", "-q", "origin", "HEAD:refs/heads/main")
    sh(seed, "git", "checkout", "-q", "-b", "dev")
    commit(seed, "robot.py", "dev 1\n", "dev 1")
    sh(seed, "git", "push", "-q", "origin", "dev")
    sh(tmp, "git", "clone", "-q", str(origin), str(clone))
    (clone / ".env").write_text("ROBOT=1\n")
    commit(seed, "robot.py", "dev 2\n", "dev 2")  # after the clone, so its origin/dev is stale until a fetch
    sh(seed, "git", "push", "-q", "origin", "dev")

    bin_dir = tmp / "project-bin"
    bin_dir.mkdir()
    (bin_dir / "orca").write_text(FAKE_ORCA)
    (bin_dir / "orca").chmod(0o755)
    state = tmp / "orca-project-state.json"
    clone = clone.resolve()
    state.write_text(json.dumps({
        "repos": [{"id": "robot1", "path": str(clone), "displayName": "OM.Robot",
                   "hookSettings": {"scripts": {"setup": "cp $ORCA_ROOT_PATH/.env* $ORCA_WORKTREE_PATH/"}}}],
        "owners": {str(clone): "robot1"}, "parents": {}, "names": {}, "parent_repo": "aio1",
        # Orca keeps every repo's worktrees in one folder, <workspaces>/<repo>/<name>
        "workspaces": str(family["parent"].parent.parent)}))
    monkeypatch.setenv("ORCA_PROJECT_STATE", str(state))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return {"seed": seed, "clone": clone, "state": state, "newest_dev": sh(seed, "git", "rev-parse", "HEAD"),
            "child": family["parent"].parent.parent / "OM.Robot" / "feat-round2"}


def add(family, project_name="OM.Robot", branch=None, base=None, dry_run=False):
    return add_module.add(family["parent"], project_name, branch, base, dry_run)


def test_creates_the_child_from_the_newest_origin_dev_and_pushes_it(family, project):
    result = add(family)
    child = project["child"]
    assert result["ok"], result["notes"]
    assert (result["action"], result["path"]) == ("created", str(child))
    assert (result["branch"], result["base"], result["tracks"]) == ("feat/round2", "origin/dev", "origin/feat/round2")
    assert result["base_sha"] == project["newest_dev"]  # fetched first, not the clone's stale origin/dev
    assert sh(child, "git", "rev-parse", "HEAD") == project["newest_dev"]
    assert sh(child, "git", "ls-remote", "--heads", "origin", "feat/round2")
    assert (child / ".env").read_text() == "ROBOT=1\n"  # the project's setup hook ran
    assert sh(project["clone"], "git", "branch", "--show-current") == "main"  # the clone was not switched
    state = json.loads(project["state"].read_text())
    assert state["parents"][str(child)] == f"aio1::{family['parent']}"
    assert state["names"][str(child)] == "feat/round2"
    assert result["repos_row"] == f"| OM.Robot | {child} | feat/round2 |"


def test_dry_run_changes_nothing_and_names_the_folder_the_create_makes(family, project, capfd):
    assert add_module.main(["OM.Robot", "--from", str(family["parent"]), "--dry-run"]) == 0
    dry = json.loads(capfd.readouterr().out)
    assert (dry["action"], dry["base"], dry["base_sha"]) == ("would create", "origin/dev", project["newest_dev"])
    assert any(line.startswith("orca worktree create --repo id:robot1 --name feat-round2 --branch feat/round2 "
                               "--base-branch origin/dev") for line in dry["would_run"])
    assert any("push --quiet -u origin feat/round2" in line for line in dry["would_run"])
    assert not project["child"].exists()
    assert not sh(project["seed"], "git", "ls-remote", "--heads", "origin", "feat/round2")
    assert add(family)["path"] == dry["path"]


def test_reuses_a_checkout_already_on_the_branch_and_moves_nothing(family, project):
    first = add(family)
    commit(project["seed"], "robot.py", "dev 3\n", "dev 3")
    sh(project["seed"], "git", "push", "-q", "origin", "dev")
    again = add(family)
    assert (again["action"], again["path"], again["tracks"]) == ("reused", first["path"], "origin/feat/round2")
    assert again["notes"] == ["feat-round2 is 1 commit(s) behind origin/dev; merging them is yours"]
    assert sh(project["child"], "git", "rev-parse", "HEAD") == first["base_sha"]  # not moved
    # a checkout made by hand, which Orca does not list, is reused the same way
    by_hand = family["tmp"].resolve() / "by-hand"
    sh(project["clone"], "git", "worktree", "add", "-q", "-b", "feat/by-hand", str(by_hand), "origin/main")
    hand = add(family, branch="feat/by-hand")
    assert (hand["action"], hand["path"]) == ("reused", str(by_hand))
    assert hand["notes"][-1] == f"{by_hand} was not made by Orca, so Orca shows it under no parent"


def test_stops_when_the_branch_exists_with_no_checkout_on_it(family, project):
    sh(project["seed"], "git", "push", "-q", "origin", "HEAD:refs/heads/feat/round2")
    with pytest.raises(Stop, match=r"OM.Robot's feat/round2 already exists \(on origin\) with no checkout on it"):
        add(family)
    assert not project["child"].exists()


def test_base_is_origin_s_default_branch_when_there_is_no_dev(family, project):
    sh(project["seed"], "git", "push", "-q", "origin", "--delete", "dev")
    assert add(family, dry_run=True)["base"] == "origin/main"  # the fetch pruned the clone's stale origin/dev
    assert add(family, base="main", dry_run=True)["base"] == "origin/main"
    with pytest.raises(Stop, match="nope is not in OM.Robot, not even on origin"):
        add(family, base="nope", dry_run=True)


def test_adds_a_clone_orca_does_not_know_by_its_path(family, project):
    state = json.loads(project["state"].read_text())
    project["state"].write_text(json.dumps({**state, "repos": [], "owners": {}}))
    with pytest.raises(Stop, match="Orca has no repo named OM.Robot; pass the path to its clone"):
        add(family)
    dry = add(family, project_name=str(project["clone"]), dry_run=True)
    assert dry["would_run"][0] == f"orca repo add --path {project['clone']} --json"
    result = add(family, project_name=str(project["clone"]))
    assert result["ok"], result["notes"]
    assert [repo["path"] for repo in json.loads(project["state"].read_text())["repos"]] == [str(project["clone"])]


def test_refuses_this_worktree_s_own_repo_and_its_submodules(family, project):
    with pytest.raises(Stop, match="is this worktree's own repo"):
        add(family, project_name=str(family["main"]))
    with pytest.raises(Stop, match="backend is this worktree's backend submodule"):
        add(family, project_name=str(family["main"] / "backend"))
    assert not project["child"].exists()
