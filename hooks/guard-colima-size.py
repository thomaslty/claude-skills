#!/usr/bin/env python3
"""PreToolUse guard (Bash): refuse `colima start` / `colima restart` with a size flag.

The VM size lives in ~/.colima/default/colima.yaml. A --memory, --cpu or --disk flag
(or -m, -c, -d, also the --memory=8 form) on start or restart resizes it behind that file's back.
Words that only appear inside quotes (echo, grep, a commit message) are not commands.
Exit 2 refuses the tool call and shows the message to Claude.
"""
import json
import os
import re
import shlex
import sys

SIZE = re.compile(r"^(--(memory|cpu|disk)(=.*)?|-[mcd](=.*|\d+)?)$")
PREFIXES = {"sudo", "command", "env", "builtin", "exec", "nohup", "time"}


def segments(command: str) -> list[str]:
    """Split on ; | & and newline, but not inside quotes."""
    out, cur, quote = [], [], ""
    for ch in command:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            cur.append(ch)
        elif ch in ";|&\n":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return out


def words(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def main() -> None:
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Bash":
        return
    for segment in segments((data.get("tool_input") or {}).get("command", "")):
        tokens = words(segment)
        while tokens and ("=" in tokens[0] and not tokens[0].startswith("-") or tokens[0] in PREFIXES):
            tokens = tokens[1:]
        if len(tokens) < 2 or os.path.basename(tokens[0]) != "colima" or tokens[1] not in {"start", "restart"}:
            continue
        for arg in tokens[2:]:
            if SIZE.match(arg):
                sys.stderr.write(
                    f"Refused: `colima {tokens[1]}` with {arg} changes the VM size. The size is set in "
                    "~/.colima/default/colima.yaml; run `colima start` with no size flag.\n"
                )
                sys.exit(2)


if __name__ == "__main__":
    main()
