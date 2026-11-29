#!/usr/bin/env python3
"""UserPromptSubmit guard: /dev:2-implement and /dev:3-review start on a light context.

When the prompt starts with one of them and the last assistant entry in the transcript shows more than
150,000 tokens of context (input + cache read + cache creation), the prompt is refused.
Any other prompt, or a transcript that cannot be read, passes. Exit 2 blocks the prompt.
"""
import json
import os
import re
import sys

PHASE = re.compile(r"^\s*/dev:(2-implement|3-review)(\s|$)")
LIMIT = 150_000
TAIL = 1_000_000


def last_context(transcript: str):
    try:
        size = os.path.getsize(transcript)
        with open(transcript, "rb") as f:
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("type") == "assistant":
            message = entry.get("message")
            usage = message.get("usage") if isinstance(message, dict) else None
            if isinstance(usage, dict):
                keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                try:
                    return sum(int(usage.get(k) or 0) for k in keys)
                except (TypeError, ValueError):
                    return None
    return None


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if not PHASE.match(str(data.get("prompt") or "")):
        return
    transcript = data.get("transcript_path") or ""
    tokens = last_context(transcript) if transcript else None
    if tokens is not None and tokens > LIMIT:
        sys.stderr.write(
            f"Refused: this session holds {tokens:,} tokens of context (limit {LIMIT:,}). "
            "Run /compact or /clear first, then send the phase again.\n"
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
