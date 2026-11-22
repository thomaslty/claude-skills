"""create_worktree_from_here, carry_from_parent and sync_from_parent on the made-up family in conftest.py."""
from __future__ import annotations

import subprocess

import pytest

import carry_from_parent as carry_module
import create_worktree_from_here as create_module
import sync_from_parent as sync_module
from carry_from_parent import Stop, branch_name, typed_text
from conftest import SETUP_HOOK, commit, sh


@pytest.mark.parametrize("name", ["feat-dealer-request-rrsp", "feat/dealer-request-rrsp", "origin/feat-x-y",
                                  "origin-feat-x", "fix-a-b-c"])
def test_branch_name_is_the_setup_hook_s_rule(name):
    rule = SETUP_HOOK.split("for repo")[0].split("git submodule update --init --recursive\n")[1] + 'echo "$BRANCH"'
    hook = subprocess.run(["bash", "-c", rule], env={"ORCA_WORKSPACE_NAME": name}, capture_output=True, text=True,
                          timeout=10).stdout.strip()
    assert branch_name(name) == hook


def test_typed_text_keeps_only_what_you_typed():
    assert typed_text({"type": "user", "origin": {"kind": "human"}, "message": {"content": "use the excel"}}) == "use the excel"
    assert typed_text({"type": "user", "isMeta": True, "message": {"content": "# Development Guideline"}}) == ""
    assert typed_text({"type": "user", "toolUseResult": {}, "message": {"content": [{"type": "tool_result"}]}}) == ""
    assert typed_text({"type": "user", "origin": {"kind": "task-notification"},
                       "message": {"content": "<task-notification>done</task-notification>"}}) == ""
    assert typed_text({"type": "user", "message": {"content": "<local-command-stdout>Goal set</local-command-stdout>"}}) == ""
    assert typed_text({"type": "user", "message": {
        "content": "<command-name>/goal</command-name>\n<command-args>run the full cycle</command-args>"}}) == (
        "/goal run the full cycle")
    # a review run through the SDK sends its 4,000-line prompt as a user turn
    assert typed_text({"type": "user", "promptSource": "sdk", "turnOrigin": "sdk", "entrypoint": "sdk-py",
                       "message": {"content": "Review this change for security vulnerabilities."}}) == ""
    assert typed_text({"type": "user", "promptSource": "queued", "turnOrigin": "human", "origin": {"kind": "human"},
                       "message": {"content": "all auto port pick"}}) == "all auto port pick"
    assert typed_text({"type": "user", "origin": {"kind": "human"}, "message": {"content": [
        {"type": "text", "text": "this is ugly"}, {"type": "image"}]}}) == "this is ugly"


def head(repo, ref="HEAD"):
    return sh(repo, "git", "rev-parse", ref)


def test_create_starts_every_repo_from_the_parent_and_links_it(family):
    parent = family["parent"]
    result = create_module.create(parent, "feat-rrsp", dry_run=False)
    child = family["work"] / "feat-rrsp"
    assert result["ok"], result["rows"]
    assert [row["repo"] for row in result["rows"]] == ["root", "backend", "frontend", "orca"]
    assert sh(child, "git", "branch", "--show-current") == "feat/rrsp"
    assert head(child) == head(parent)  # the root starts at the parent's commit
    for name in ("backend", "frontend"):
        assert sh(child / name, "git", "branch", "--show-current") == "feat/rrsp"
        assert head(child / name) == head(parent / name, "origin/feat/round2")  # not origin/dev
        assert sh(child / name, "git", "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/feat/rrsp"
    assert sh(child, "git", "ls-remote", "--heads", "origin", "feat/rrsp")  # the root branch is pushed too
    assert (child / ".env.local").read_text() == "VITE_ENV=development\n"  # the hook's copy from the main checkout
    # the parent's newest decisions came along, and only what you typed
    assert (child / "docs" / "fields.csv").read_text() == "field\nreason code\n"
    assert (child / "plan.md").read_text() == "plan v2, being written\n"
    assert {row["path"]: row["action"] for row in result["carried"]["files"]} == {
        "docs/fields.csv": "copied", "plan.md": "updated"}
    chat = (child / "dev" / "rrsp" / "inherit" / "parent-chat.md").read_text()
    assert "the excel is the golden source" in chat
    assert "Skill text" not in chat and "ls output" not in chat and "an answer" not in chat


def test_create_stops_when_the_name_is_taken(family):
    sh(family["parent"] / "backend", "git", "push", "-q", "origin", "HEAD:refs/heads/feat/rrsp")
    with pytest.raises(Stop, match=r"feat/rrsp already exists \(backend, origin\)"):
        create_module.create(family["parent"], "feat/rrsp", dry_run=False)
    assert not (family["work"] / "feat-rrsp").exists()


def test_create_starts_from_the_pushed_tip_and_says_what_it_left(family):
    parent = family["parent"]
    pushed = head(parent / "backend")
    commit(parent / "backend", "app.txt", "not pushed\n", "work in progress")
    result = create_module.create(parent, "feat-rrsp", dry_run=False)
    assert head(family["work"] / "feat-rrsp" / "backend") == pushed
    assert result["notes"] == ["backend: feat-round2 has 1 commit(s) not pushed yet, not carried"]


def test_dry_run_changes_nothing(family):
    result = create_module.create(family["parent"], "feat-rrsp", dry_run=True)
    assert any("push --quiet origin" in line and "refs/heads/feat/rrsp" in line for line in result["would_run"])
    assert not (family["work"] / "feat-rrsp").exists()
    assert not sh(family["parent"] / "backend", "git", "ls-remote", "--heads", "origin", "feat/rrsp")


def test_carry_keeps_a_file_the_child_changed(family):
    parent = family["parent"]
    create_module.create(parent, "feat-rrsp", dry_run=False)
    child = family["work"] / "feat-rrsp"
    (child / "docs" / "fields.csv").write_text("the child's own edit\n")
    (parent / "docs" / "fields.csv").write_text("field\nreason code\ntaxed to\n")
    (parent / "docs" / "new.csv").write_text("new\n")
    rows = {row["path"]: row["action"] for row in carry_module.carry_files(parent, child, "feat/rrsp")}
    assert rows == {"docs/fields.csv": "kept yours", "docs/new.csv": "copied", "plan.md": "same"}
    assert (child / "docs" / "fields.csv").read_text() == "the child's own edit\n"


def test_sync_merges_the_parent_s_new_commits_into_every_repo(family):
    parent = family["parent"]
    create_module.create(parent, "feat-rrsp", dry_run=False)
    child = family["work"] / "feat-rrsp"
    # the parent's session commits what it was writing, and moves backend on
    sh(parent, "git", "add", "docs/fields.csv", "plan.md")
    sh(parent, "git", "commit", "-q", "-m", "round2: plan v2 and the fields")
    commit(parent / "backend", "app.txt", "round2 step 2\n", "step 2")
    sh(parent / "backend", "git", "push", "-q", "origin", "feat/round2")
    result = sync_module.sync(child, dry_run=False)
    assert [(row["repo"], row["commits"]) for row in result["rows"]] == [("root", 1), ("backend", 1), ("frontend", 0)]
    assert sorted(result["put_back"]) == ["docs/fields.csv", "plan.md"]
    assert (child / "plan.md").read_text() == "plan v2, being written\n"  # now from the merge
    assert sh(child, "git", "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all") == ""
    assert (child / "backend" / "app.txt").read_text() == "round2 step 2\n"
    assert head(child / "backend") == head(child / "backend", "origin/feat/rrsp")  # pushed


def test_sync_stops_on_your_own_edits_and_on_a_conflict(family):
    parent = family["parent"]
    create_module.create(parent, "feat-rrsp", dry_run=False)
    child = family["work"] / "feat-rrsp"
    (child / "ticket.md").write_text("the child's edit\n")
    with pytest.raises(Stop, match=r"commit or drop your edits first \(root: ticket.md\)"):
        sync_module.sync(child, dry_run=False)
    sh(child, "git", "commit", "-q", "-am", "rrsp ticket")
    commit(parent, "ticket.md", "the parent's edit\n", "round2 ticket")
    with pytest.raises(Stop, match=r"root: merging feat/round2 conflicts in ticket.md; merge aborted"):
        sync_module.sync(child, dry_run=False)
    still_merging = subprocess.run(["git", "-C", str(child), "rev-parse", "-q", "--verify", "MERGE_HEAD"], timeout=10)
    assert still_merging.returncode != 0  # aborted, the child is as it was
