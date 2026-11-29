"""Test helper: run a guard script as a subprocess with a JSON payload on stdin."""
import json
import os
import subprocess

HOOKS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(script, payload, env=None):
    full_env = {"PATH": os.environ.get("PATH", "")}
    full_env.update(env or {})
    p = subprocess.run(
        ["python3", "-I", os.path.join(HOOKS, script)],
        input=json.dumps(payload), capture_output=True, text=True, env=full_env, timeout=20,
    )
    return p.returncode, p.stdout, p.stderr


def bash(command):
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}


def write_tool(path, tool="Write"):
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {key: path}}
