#!/usr/bin/env python3
"""PreToolUse guard: refuse any write to an env file other than .env.local* or *.example.

`.env`, `.env.dev<N>`, `.env.uat<N>`, `.env.prod<N>` and any other `.env.*` are
Thomas's and read only. Only files whose name starts with `.env.local` or ends with
`.example` (like `.env.example`, which holds no secrets) may be created or changed. Reading (cat, grep, source, `set -a; .`) is never refused.
Exit 2 refuses the tool call and shows the message to Claude.
"""
import json
import os
import re
import shlex
import sys

ENV_NAME = re.compile(r"^\.env(\..+)?$")
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SEPARATORS = re.compile(r"\|\||&&|[;|\n&]")
# `>`, `>>`, `>|`, `2>` and `&>` followed by a target; `2>&1` has no file target
REDIRECT = re.compile(r"(?<![<>])>{1,2}\|?\s*([^\s;&|<>()]+)")
PREFIXES = {"sudo", "command", "env", "builtin", "exec", "nohup", "time"}


def guarded(path: str) -> bool:
    name = os.path.basename(path.strip("'\""))
    return bool(ENV_NAME.match(name)) and not name.startswith(".env.local") and not name.endswith(".example")


def refuse(path: str) -> None:
    sys.stderr.write(
        f"Refused: {path} is Thomas's env file and read only. "
        "Write .env.local* instead (CLAUDE.md top rule).\n"
    )
    sys.exit(2)


def words(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def check_segment(segment: str) -> None:
    tokens = words(segment)
    while tokens and ("=" in tokens[0] and not tokens[0].startswith("-") or tokens[0] in PREFIXES):
        tokens = tokens[1:]
    if not tokens:
        return
    cmd, args = os.path.basename(tokens[0]), tokens[1:]
    plain = [a for a in args if not a.startswith("-")]
    if cmd in {"rm", "unlink", "truncate", "shred", "mv", "tee"}:
        for a in plain:
            if guarded(a):
                refuse(a)
    elif cmd in {"cp", "install", "ln", "rsync", "ditto"}:
        if plain and guarded(plain[-1]):
            refuse(plain[-1])
    elif cmd in {"sed", "gsed"}:
        if any(a.startswith("-i") or a.startswith("--in-place") for a in args):
            for a in plain:
                if guarded(a):
                    refuse(a)
    elif cmd == "perl":
        if any(re.match(r"^-[A-Za-z]*i", a) for a in args):
            for a in plain:
                if guarded(a):
                    refuse(a)
    elif cmd == "dd":
        for a in args:
            if a.startswith("of=") and guarded(a[3:]):
                refuse(a[3:])


def main() -> None:
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    tool_input = data.get("tool_input") or {}
    if tool in FILE_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if path and guarded(path):
            refuse(path)
        return
    if tool != "Bash":
        return
    command = tool_input.get("command", "")
    for match in REDIRECT.finditer(command):
        if guarded(match.group(1)):
            refuse(match.group(1))
    for segment in SEPARATORS.split(command):
        check_segment(segment)


if __name__ == "__main__":
    main()
