"""Checks for ~/.claude/scripts/orca/sync_latest.py, which no repo tracks: these tests are its only check.

Run them with:
  python3 -m pytest -q ~/.claude/scripts/orca/tests/test_sync_latest.py

A made-up worktree in a temp folder: bare origins for root, backend and sdk, a parent worktree on feat/x whose
root holds backend as a submodule, and a child worktree of sdk on feat/x. A fake `orca` on PATH names the child,
so nothing reaches Azure DevOps or your real Orca.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sync_latest as sync_module  # noqa: E402
from carry_from_parent import Stop  # noqa: E402

FAKE_ORCA = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
path = str(Path(args[args.index("--worktree") + 1].removeprefix("path:")).resolve())
kids = json.loads(os.environ["ORCA_FAKE_CHILDREN"]).get(path, [])
print(json.dumps({"ok": True, "result": {"worktree": {"childWorktreeIds": [f"repo2::{kid}" for kid in kids]}}}))
'''


def sh(cwd: Path, *command: str) -> str:
    return subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True, timeout=60).stdout.strip()


def commit(repo: Path, name: str, text: str, message: str) -> str:
    (repo / name).write_text(text)
    sh(repo, "git", "add", name)
    sh(repo, "git", "commit", "-q", "-m", message)
    return sh(repo, "git", "rev-parse", "HEAD")


def on_dev(tmp: Path, origin: Path, name: str, change) -> str:
    """Pushes one new commit to origin's dev, made by change(clone), and gives its sha."""
    clone = tmp / "seeds" / f"{name}-{len(list((tmp / 'seeds').glob(name + '-*')))}"
    sh(tmp, "git", "clone", "-q", "-b", "dev", str(origin / f"{name}.git"), str(clone))
    change(clone)
    sh(clone, "git", "push", "-q", "origin", "dev")
    return sh(clone, "git", "rev-parse", "HEAD")


@pytest.fixture
def family(tmp_path, monkeypatch):
    tmp = tmp_path.resolve()
    (tmp / "empty.gitconfig").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp / "empty.gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for index, (key, value) in enumerate([("protocol.file.allow", "always"), ("init.defaultBranch", "main"),
                                          ("advice.detachedHead", "false"), ("user.name", "Test"),
                                          ("user.email", "test@example.com")]):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", value)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "5")

    origin, seeds = tmp / "origin", tmp / "seeds"
    seeds.mkdir()
    for name in ("root", "backend", "sdk"):
        sh(tmp, "git", "init", "-q", "--bare", str(origin / f"{name}.git"))
    for name in ("backend", "sdk"):
        seed = seeds / name
        sh(tmp, "git", "clone", "-q", str(origin / f"{name}.git"), str(seed))
        commit(seed, "app.txt", "dev\n", "dev")
        sh(seed, "git", "push", "-q", "origin", "HEAD:refs/heads/dev")
        sh(seed, "git", "checkout", "-q", "-b", "feat/x")
        commit(seed, "feat.txt", "feat\n", "feat")
        sh(seed, "git", "push", "-q", "origin", "feat/x")
    seed = seeds / "root"
    sh(tmp, "git", "clone", "-q", str(origin / "root.git"), str(seed))
    sh(seed, "git", "submodule", "add", "-q", "-b", "dev", str(origin / "backend.git"), "backend")
    commit(seed, "plan.md", "plan v1\n", "dev")
    sh(seed, "git", "push", "-q", "origin", "HEAD:refs/heads/dev")
    sh(seed, "git", "checkout", "-q", "-b", "feat/x")
    commit(seed, "ticket.md", "ticket\n", "feat")
    sh(seed, "git", "push", "-q", "origin", "feat/x")

    parent, child = tmp / "work" / "parent", tmp / "work" / "child"
    sh(tmp, "git", "clone", "-q", "-b", "feat/x", str(origin / "root.git"), str(parent))
    sh(parent, "git", "submodule", "update", "-q", "--init")
    sh(parent / "backend", "git", "checkout", "-q", "feat/x")  # ahead of the commit the root records, as in the AIO
    sh(tmp, "git", "clone", "-q", "-b", "feat/x", str(origin / "sdk.git"), str(child))

    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    (bin_dir / "orca").write_text(FAKE_ORCA)
    (bin_dir / "orca").chmod(0o755)
    monkeypatch.setenv("ORCA_FAKE_CHILDREN", json.dumps({str(parent): [str(child)]}))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return {"tmp": tmp, "origin": origin, "parent": parent, "child": child}


def head(repo: Path, ref: str = "HEAD") -> str:
    return sh(repo, "git", "rev-parse", ref)


def holds(repo: Path, sha: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, "HEAD"], timeout=60).returncode == 0


def move_dev(family, backend_in_root: bool = True) -> dict:
    tmp, origin = family["tmp"], family["origin"]
    backend = on_dev(tmp, origin, "backend", lambda c: commit(c, "app.txt", "dev 2\n", "dev 2"))
    sdk = on_dev(tmp, origin, "sdk", lambda c: commit(c, "app.txt", "dev 2\n", "dev 2"))

    def root_change(clone: Path) -> None:
        if backend_in_root:
            sh(clone, "git", "update-index", "--cacheinfo", f"160000,{backend},backend")
        commit(clone, "plan.md", "plan v2\n", "dev 2")
    root = on_dev(tmp, origin, "root", root_change)
    return {"backend": backend, "sdk": sdk, "root": root}


def test_merges_dev_into_every_repo_and_the_child_and_records_backend_in_the_root(family):
    parent, child = family["parent"], family["child"]
    dev = move_dev(family)
    result = sync_module.sync(parent / "backend", "dev")  # run from inside a submodule, the short name
    assert [(Path(r["worktree"]).name, r["repo"], r["from"], r["commits"], r["result"]) for r in result["rows"]] == [
        ("parent", "backend", "origin/dev", 1, "merged"), ("parent", "root", "origin/dev", 1, "merged"),
        ("child", "root", "origin/dev", 1, "merged")]
    assert holds(parent / "backend", dev["backend"]) and holds(parent, dev["root"]) and holds(child, dev["sdk"])
    assert sh(parent / "backend", "git", "branch", "--show-current") == "feat/x"
    backend = head(parent / "backend")
    assert result["recorded"] == [{"worktree": str(parent), "commit": sh(parent, "git", "rev-parse", "--short=9", "HEAD"),
                                   "subject": f"Merge origin/dev into feat/x: backend at {backend[:9]}"}]
    assert head(parent, "HEAD:backend") == backend
    assert sh(parent, "git", "status", "--porcelain") == ""
    assert head(parent, "origin/feat/x") != head(parent)  # nothing pushed


def test_a_root_conflict_on_backend_takes_backend_s_merged_head(family):
    parent = family["parent"]
    sh(parent, "git", "add", "backend")  # the root records backend's feat/x head, as dev records its dev 2
    sh(parent, "git", "commit", "-q", "-m", "feat: backend at feat")
    move_dev(family)
    result = sync_module.sync(parent, "origin/dev")
    assert head(parent, "HEAD:backend") == head(parent / "backend")
    assert result["recorded"] == []  # the merge commit itself records it
    assert len(sh(parent, "git", "log", "-1", "--format=%P").split()) == 2


def test_uncommitted_edits_stop_it_before_any_merge(family):
    parent, child = family["parent"], family["child"]
    move_dev(family)
    before = head(parent / "backend")
    (child / "feat.txt").write_text("an edit\n")
    with pytest.raises(Stop, match=r"child: feat\.txt"):
        sync_module.sync(parent, "origin/dev")
    assert head(parent / "backend") == before


def test_a_file_conflict_stops_with_the_merge_left_in_place(family):
    parent = family["parent"]
    commit(parent, "plan.md", "plan on feat\n", "feat: plan")
    move_dev(family, backend_in_root=False)
    with pytest.raises(Stop, match=r"parent: merging origin/dev conflicts in plan\.md; the merge is left in place"):
        sync_module.sync(parent, "origin/dev")
    assert sh(parent, "git", "rev-parse", "-q", "--verify", "MERGE_HEAD")
