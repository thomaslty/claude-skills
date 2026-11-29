"""Stop hook: when a turn added or changed an alembic revision, make Claude say
out loud how that revision reaches a real database.

Origin: 2026-09-16. Revision 0004 was written for the SSO registry and left as a
manual step. `Omega.SSO/start.sh` runs uvicorn and nothing else, so the revision
never ran on deploy and `POST /api/sso-config/tenant` answered 500 with "Cannot
insert the value NULL into column 'id'" on aisql-omegasso-uat.

Silent unless a revision file actually moved this turn, so it costs nothing on a
turn that did not touch migrations.
"""
import json
import os
import re
import subprocess
import sys

REVISION = re.compile(r"(^|/)versions/[^/]+\.py$")

REASON = (
    "ALEMBIC REVISION TOUCHED THIS TURN: {listed}. Before you finish, say in "
    "your answer which command runs it on a deployed container, and point at "
    "the line that does it - a lifespan/startup call like the "
    "robot_migrate.upgrade_head() in backend/main.py, or an entrypoint that "
    "runs `alembic upgrade head` before the server starts. If nothing runs it, "
    "say so plainly, name EVERY database that needs it (dev, uat and prod are "
    "separate databases), and give the exact command for each. Writing a "
    "revision and leaving it to be run by hand is the mistake this hook exists "
    "to catch."
)


def git(cwd, *args):
    try:
        out = subprocess.run(["git", "-C", cwd, *args], capture_output=True,
                             text=True, timeout=10)
    except Exception:
        return ""
    return out.stdout if out.returncode == 0 else ""


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return

    # The harness sets this on the re-run after a block. Without the guard the
    # hook would block the same turn forever.
    if payload.get("stop_hook_active"):
        return

    cwd = payload.get("cwd") or os.getcwd()
    if not git(cwd, "rev-parse", "--show-toplevel").strip():
        return

    # Uncommitted work plus the last commit, because a turn often ends committed.
    touched = [line[3:].strip() for line in
               git(cwd, "status", "--porcelain").splitlines()]
    touched += git(cwd, "diff-tree", "--no-commit-id", "--name-only",
                   "-r", "HEAD").splitlines()

    hits = sorted({p for p in touched if p and REVISION.search(p)})
    if not hits:
        return

    listed = ", ".join(hits[:4]) + (" and more" if len(hits) > 4 else "")
    print(json.dumps({"decision": "block",
                      "reason": REASON.format(listed=listed)}))


if __name__ == "__main__":
    main()
