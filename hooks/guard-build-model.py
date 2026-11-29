#!/usr/bin/env python3
"""PreToolUse guard (Edit, Write, MultiEdit, NotebookEdit): code is not built by the most expensive model.

Refuses a write to a code file when the context making the call runs a model whose id contains
`fable` or `mythos`. The hook payload has no model field (only SessionStart has one), so the model is
the last assistant entry's message.model in the transcript tail: the main transcript, or inside a
subagent (payload has agent_id) <session>/subagents/agent-<agent_id>.jsonl next to it.
When the model cannot be read the call passes and nothing is printed.
Exit 2 refuses the tool call and shows the message to Claude.
"""
import json
import os
import sys

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
CODE = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".sql", ".css", ".scss", ".html", ".cs", ".sh"}
EXPENSIVE = ("fable", "mythos")
TAIL = 1_000_000


def is_tmp(path: str) -> bool:
    roots = ["/tmp", "/private/tmp"]
    if os.environ.get("TMPDIR"):
        roots.append(os.environ["TMPDIR"])
    real = os.path.realpath(path)
    for root in roots:
        for r in {root.rstrip("/"), os.path.realpath(root)}:
            if r and (real == r or real.startswith(r + "/") or path.startswith(r + "/")):
                return True
    return False


def last_model(transcript: str) -> str:
    try:
        size = os.path.getsize(transcript)
        with open(transcript, "rb") as f:
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("type") == "assistant":
            message = entry.get("message")
            model = message.get("model") if isinstance(message, dict) else None
            if isinstance(model, str) and model and not model.startswith("<"):
                return model
    return ""


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if data.get("tool_name") not in FILE_TOOLS:
        return
    tool_input = data.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not path or os.path.splitext(path)[1].lower() not in CODE or is_tmp(path):
        return
    transcript = data.get("transcript_path") or ""
    if not transcript:
        return
    if data.get("agent_id"):
        transcript = os.path.join(transcript[: -len(".jsonl")], "subagents", f"agent-{data['agent_id']}.jsonl")
    model = last_model(transcript)
    if any(word in model.lower() for word in EXPENSIVE):
        sys.stderr.write(
            f"Refused: {path} is code and this context runs {model}. Code is not built by the most expensive "
            "model: start a Sonnet or Opus agent for the build.\n"
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
