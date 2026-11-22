#!/usr/bin/env python3
"""Copy a parent worktree's newest decisions into its child, the part git does not carry yet.

Usage: carry_from_parent.py <child worktree> --parent <parent worktree> [--dry-run]

Commits, pushed sub-repo branches and Claude memory reach the child through git and the shared memory folder.
This copies the rest: the parent's untracked root files and its uncommitted edits of tracked ones, like a
ticket.md another session is still writing, and the lines you typed in the parent's Claude sessions, into
dev/<slug>/inherit/parent-chat.md. A file the child changed since the last carry is kept, never overwritten.
create_worktree_from_here.py and sync_from_parent.py run it; it prints JSON.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TIMEOUT = 120  # seconds for one git or orca call; a fetch from Azure DevOps is the slowest
# text the harness puts in a user turn, not words you typed
NOT_TYPED = ("<local-command", "<task-notification", "<system-reminder", "<bash-", "<user-memory", "Caveat:")


class Stop(Exception):
    """A step that cannot go on; its text is the one line the command shows."""


def run(*command: str, cwd: Path | None = None, timeout: float = TIMEOUT, check: bool = True) -> str:
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Stop(f"{' '.join(command[:4])} did not answer in {timeout:.0f}s")
    if check and done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Stop(f"{' '.join(command)}: {said[-1] if said else f'exit {done.returncode}'}")
    return done.stdout.strip() if done.returncode == 0 else ""


def git(repo: Path, *args: str, check: bool = True, timeout: float = TIMEOUT) -> str:
    return run("git", "-C", str(repo), *args, check=check, timeout=timeout)


def orca(*args: str) -> dict:
    """An orca CLI call's `result`, read from its --json reply."""
    reply = run("orca", *args, "--json")
    try:
        return json.loads(reply)["result"]
    except (ValueError, KeyError):
        raise Stop(f"orca {' '.join(args[:2])} gave no result: {reply[:200]}")


def branch_name(name: str) -> str:
    """Orca's setup hook's rule: feat-dealer-request-rrsp or origin/feat-dealer-request-rrsp -> feat/dealer-request-rrsp."""
    name = name.removeprefix("origin/").removeprefix("origin-")
    return name if "/" in name else name.replace("-", "/", 1)


def slug(branch: str) -> str:
    """feat/dealer-request-rrsp -> dealer-request-rrsp, the folder under dev/ that holds the carried files' record."""
    return branch.split("/", 1)[-1].replace("/", "-")


def submodules(repo: Path) -> list[str]:
    if not (repo / ".gitmodules").is_file():
        return []
    listed = git(repo, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$", check=False)
    return [line.split(" ", 1)[1] for line in listed.splitlines() if " " in line]


def parent_files(parent: Path) -> list[str]:
    """The parent's root files git would not carry: untracked ones, and tracked ones edited but not committed."""
    untracked = git(parent, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    edited = git(parent, "diff", "--name-only", "-z", "HEAD").split("\0")
    skip = set(submodules(parent))
    return sorted({path for path in [*untracked, *edited] if path and path not in skip and (parent / path).is_file()})


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inherit_dir(child: Path, branch: str) -> Path:
    return child / "dev" / slug(branch) / "inherit"


def unchanged_in_git(child: Path, path: str) -> bool:
    """True when the child's copy is the one its last commit holds, so a carry may replace it."""
    tracked = git(child, "ls-files", "--error-unmatch", "--", path, check=False)
    return bool(tracked) and not git(child, "status", "--porcelain", "--", path, check=False)


def carry_files(parent: Path, child: Path, branch: str, dry_run: bool = False) -> list[dict]:
    """[{"path", "action"}]: copied, updated, same, or kept yours when the child changed its copy since the last carry."""
    record = inherit_dir(child, branch) / "manifest.json"
    carried = json.loads(record.read_text()) if record.is_file() else {}
    rows = []
    for path in parent_files(parent):
        source, target = parent / path, child / path
        new = digest(source)
        if target.is_file():
            old = digest(target)
            if old == new:
                carried[path] = new
                rows.append({"path": path, "action": "same"})
                continue
            if carried.get(path) != old and not unchanged_in_git(child, path):
                rows.append({"path": path, "action": "kept yours"})
                continue
            action = "updated"
        else:
            action = "copied"
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            carried[path] = new
        rows.append({"path": path, "action": action})
    if not dry_run:
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps(carried, indent=2, sort_keys=True) + "\n")
    return rows


def transcripts(worktree: Path) -> list[Path]:
    """The worktree's Claude session files, oldest first; Claude names the folder after the path, every
    character but letters and digits turned into a dash."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(worktree))
    return sorted(folder.glob("*.jsonl"), key=lambda path: path.stat().st_mtime)


def typed_text(entry: dict) -> str:
    """What you typed in one transcript line, or "" for tool output, skill text and the harness's notes."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary") or entry.get("isSidechain"):
        return ""
    if entry.get("toolUseResult") is not None:
        return ""
    # a prompt a program sent, like a review run through the SDK, not you
    if entry.get("promptSource") in ("sdk", "system") or entry.get("turnOrigin") in ("sdk", "task_notification") \
            or str(entry.get("entrypoint", "")).startswith("sdk"):
        return ""
    origin = (entry.get("origin") or {}).get("kind")
    if origin and origin != "human":
        return ""
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\n".join(part.get("text", "") for part in content if part.get("type") == "text")
    text = (content or "").strip()
    if text.startswith("<command-name>"):  # a slash command: its name and what you typed after it
        name = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return f"{name[1].strip() if name else ''} {args[1].strip() if args else ''}".strip()
    if origin != "human" and (text.startswith(NOT_TYPED) or text.startswith("<")):
        return ""
    return text


def typed_lines(path: Path) -> list[tuple[str, str]]:
    """[(local "2026-11-09 10:14", text)] for one session, in order."""
    lines = []
    with path.open(encoding="utf-8", errors="replace") as file:
        for raw in file:
            if '"user"' not in raw:
                continue
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if text := typed_text(entry):
                when = entry.get("timestamp", "")
                try:
                    stamp = datetime.datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone()
                    when = stamp.strftime("%Y-%m-%d %H:%M")
                except ValueError:
                    pass
                lines.append((when, text))
    return lines


def write_chat(parent: Path, child: Path, branch: str, dry_run: bool = False) -> dict:
    """dev/<slug>/inherit/parent-chat.md: every line you typed in the parent's sessions, newest session last."""
    out = inherit_dir(child, branch) / "parent-chat.md"
    sessions = [(path, typed_lines(path)) for path in transcripts(parent)]
    sessions = [(path, lines) for path, lines in sessions if lines]
    body = [f"# What you typed in {parent.name}'s Claude sessions", "",
            f"Copied by carry_from_parent.py on {datetime.datetime.now():%Y-%m-%d %H:%M}, newest session last, "
            "your messages only. The parent's plan and ticket files hold the decisions; this is the talk behind them."]
    for path, lines in sessions:
        body += ["", f"## Session {path.stem[:8]}, {lines[0][0][:10]}", ""]
        body += [f"- {when[11:]} " + text.replace("\n", "\n  ") for when, text in lines]
    if not dry_run:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(body) + "\n", encoding="utf-8")
    return {"path": str(out.relative_to(child)), "sessions": len(sessions),
            "messages": sum(len(lines) for _, lines in sessions)}


def carry(parent: Path, child: Path, branch: str, dry_run: bool = False) -> dict:
    return {"files": carry_files(parent, child, branch, dry_run), "chat": write_chat(parent, child, branch, dry_run)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("child", type=Path)
    parser.add_argument("--parent", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    child, parent = args.child.resolve(), args.parent.resolve()
    try:
        print(json.dumps(carry(parent, child, git(child, "branch", "--show-current"), args.dry_run), indent=2))
    except Stop as stop:
        print(json.dumps({"error": str(stop)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
