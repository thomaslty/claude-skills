#!/usr/bin/env python3
"""PreToolUse guard (Agent tool): keep the dev: suite agents on their own model and on a plan.

dev-researcher runs on sonnet; dev-reviewer and dev-implementer on opus (their frontmatter).
(a) a `model` parameter that names another family is refused: drop the parameter.
(b) a dev-implementer or dev-reviewer call must name a plan/<slug>/plan.md path in its prompt.
Exit 2 refuses the tool call and shows the message to Claude.
"""
import json
import re
import sys

FAMILY = {"dev-researcher": "sonnet", "dev-reviewer": "opus", "dev-implementer": "opus"}
NEEDS_PLAN = {"dev-reviewer", "dev-implementer"}
PLAN = re.compile(r"plan/[^/\s]+/plan\.md")


def refuse(message: str) -> None:
    sys.stderr.write("Refused: " + message + "\n")
    sys.exit(2)


def main() -> None:
    data = json.load(sys.stdin)
    if data.get("tool_name") not in {"Agent", "Task"}:
        return
    tool_input = data.get("tool_input") or {}
    kind = str(tool_input.get("subagent_type") or "").split(":")[-1]
    if kind not in FAMILY:
        return
    model = str(tool_input.get("model") or "").lower()
    if model and FAMILY[kind] not in model:
        refuse(
            f"{kind} runs on {FAMILY[kind]} (its frontmatter says so), but the call sets model \"{model}\". "
            "Drop the model parameter."
        )
    if kind in NEEDS_PLAN and not PLAN.search(str(tool_input.get("prompt") or "")):
        refuse(f"the {kind} prompt names no plan. Name the plan it works from, like plan/<slug>/plan.md.")


if __name__ == "__main__":
    main()
