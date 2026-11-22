"""A made-up AIO family in a temp folder: bare origins for root, backend and frontend, a main checkout, and a
parent worktree on feat/round2 in all three, like feat-dealer-request-round2. A fake `orca` on PATH does what
Orca does with git worktree add, so nothing reaches Azure DevOps or your real Orca."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Orca's setup hook for Omega.Next.AIO on 2026-11-09, without `openspec init`, which a test machine lacks
SETUP_HOOK = """\
cp -r $ORCA_ROOT_PATH/.env* $ORCA_WORKTREE_PATH/
git submodule update --init --recursive
BRANCH="${ORCA_WORKSPACE_NAME#origin/}"
BRANCH="${BRANCH#origin-}"
[[ "$BRANCH" == */* ]] || BRANCH="${BRANCH/-//}"
for repo in backend frontend; do
  git -C "$repo" fetch --prune origin
  if git -C "$repo" show-ref --verify --quiet "refs/remotes/origin/$BRANCH"; then
    git -C "$repo" checkout "$BRANCH"
    git -C "$repo" branch --set-upstream-to="origin/$BRANCH"
  else
    git -C "$repo" show-ref --verify --quiet "refs/heads/$BRANCH" || git -C "$repo" branch --no-track "$BRANCH" origin/dev
    git -C "$repo" checkout "$BRANCH"
    git -C "$repo" push -u origin "$BRANCH"
  fi
done
"""

FAKE_ORCA = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
state_file = Path(os.environ["ORCA_FAKE_STATE"])
state = json.loads(state_file.read_text())
args = sys.argv[1:]
def flag(name):
    return args[args.index(name) + 1] if name in args else None
def worktree(path):
    path = str(Path(path).resolve())
    return {"id": f"repo1::{path}", "repoId": "repo1", "path": path, "displayName": state["names"].get(path, ""),
            "parentWorktreeId": state["parents"].get(path)}
def reply(result):
    print(json.dumps({"ok": True, "result": result}))
if args[:2] == ["worktree", "show"]:
    reply({"worktree": worktree(flag("--worktree").removeprefix("path:"))})
elif args[:2] == ["repo", "show"]:
    reply({"repo": {"id": "repo1", "path": state["main"], "hookSettings": {"scripts": {"setup": state["hook"]}}}})
elif args[:2] == ["worktree", "create"]:
    path = str(Path(state["main"]).parent / flag("--name"))
    subprocess.run(["git", "-C", state["main"], "worktree", "add", "--quiet", "--no-track", "-b", flag("--branch"), path,
                    flag("--base-branch")], check=True)
    state["parents"][path] = "repo1::" + str(Path(flag("--parent-worktree").removeprefix("path:")).resolve())
    state_file.write_text(json.dumps(state))
    reply({"worktree": worktree(path)})
elif args[:2] == ["worktree", "set"]:
    state["names"][str(Path(flag("--worktree").removeprefix("path:")).resolve())] = flag("--display-name")
    state_file.write_text(json.dumps(state))
    reply({"worktree": {}})
else:
    sys.exit(f"fake orca does not know {args}")
'''


def sh(cwd: Path, *command: str) -> str:
    return subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True, timeout=60).stdout.strip()


def commit(repo: Path, name: str, text: str, message: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    sh(repo, "git", "add", name)
    sh(repo, "git", "commit", "-q", "-m", message)


@pytest.fixture(autouse=True)
def quiet_git(monkeypatch, tmp_path):
    for index, (key, value) in enumerate([("protocol.file.allow", "always"), ("init.defaultBranch", "main"),
                                          ("advice.detachedHead", "false"), ("user.name", "Test"),
                                          ("user.email", "test@example.com")]):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", value)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "5")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))


@pytest.fixture
def family(tmp_path, monkeypatch):
    origin, seed = tmp_path / "origin", tmp_path / "seed"
    for name in ("root", "backend", "frontend"):
        sh(tmp_path, "git", "init", "-q", "--bare", str(origin / f"{name}.git"))
    for name in ("backend", "frontend"):
        repo = seed / name
        sh(tmp_path, "git", "clone", "-q", str(origin / f"{name}.git"), str(repo))
        commit(repo, "app.txt", "dev\n", "dev")
        sh(repo, "git", "push", "-q", "origin", "HEAD:refs/heads/main", "HEAD:refs/heads/dev")
        sh(repo, "git", "checkout", "-q", "-b", "feat/round2")
        commit(repo, "app.txt", "round2\n", "round2")
        sh(repo, "git", "push", "-q", "origin", "feat/round2")
    root = seed / "root"
    sh(tmp_path, "git", "clone", "-q", str(origin / "root.git"), str(root))
    for name in ("backend", "frontend"):
        sh(root, "git", "submodule", "add", "-q", str(origin / f"{name}.git"), name)
    commit(root, "plan.md", "plan v1\n", "dev")
    sh(root, "git", "push", "-q", "origin", "HEAD:refs/heads/main")
    sh(root, "git", "checkout", "-q", "-b", "feat/round2")
    commit(root, "ticket.md", "round2 ticket\n", "round2")
    sh(root, "git", "push", "-q", "origin", "feat/round2")

    work = tmp_path / "workspaces"
    main, parent = work / "main", work / "feat-round2"
    sh(tmp_path, "git", "clone", "-q", "--recurse-submodules", str(origin / "root.git"), str(main))
    (main / ".env.local").write_text("VITE_ENV=development\n")
    sh(main, "git", "worktree", "add", "-q", str(parent), "feat/round2")
    sh(parent, "git", "submodule", "update", "-q", "--init")
    for name in ("backend", "frontend"):
        sh(parent / name, "git", "checkout", "-q", "feat/round2")
    # the parent's newest decisions, not committed yet
    (parent / "docs").mkdir()
    (parent / "docs" / "fields.csv").write_text("field\nreason code\n")
    (parent / "plan.md").write_text("plan v2, being written\n")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "orca").write_text(FAKE_ORCA)
    (bin_dir / "orca").chmod(0o755)
    state = tmp_path / "orca-state.json"
    state.write_text(json.dumps({"main": str(main), "hook": SETUP_HOOK, "parents": {}, "names": {}}))
    monkeypatch.setenv("ORCA_FAKE_STATE", str(state))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")

    sessions = tmp_path / "claude" / "projects" / "".join(c if c.isalnum() else "-" for c in str(parent.resolve()))
    sessions.mkdir(parents=True)
    (sessions / "s1.jsonl").write_text("\n".join(json.dumps(entry) for entry in [
        {"type": "user", "timestamp": "2026-11-09T15:14:00Z", "origin": {"kind": "human"},
         "message": {"content": "the excel is the golden source"}},
        {"type": "user", "timestamp": "2026-11-09T15:15:00Z", "isMeta": True, "message": {"content": "# Skill text"}},
        {"type": "user", "timestamp": "2026-11-09T15:16:00Z", "toolUseResult": {},
         "message": {"content": [{"type": "tool_result", "content": "ls output"}]}},
        {"type": "assistant", "timestamp": "2026-11-09T15:17:00Z", "message": {"content": "an answer"}},
    ]) + "\n")
    return {"tmp": tmp_path, "origin": origin, "main": main.resolve(), "parent": parent.resolve(), "work": work.resolve()}
