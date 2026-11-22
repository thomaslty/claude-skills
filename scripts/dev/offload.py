#!/usr/bin/env python3
"""Hand one brief to qwen through omp, wait for it, then check what it changed.

Usage:
  offload.py start   <run-dir> [--timeout <duration>]
  offload.py wait    <run-dir>
  offload.py queue
  offload.py status
  offload.py check   <run-dir>
  offload.py diff    <run-dir>
  offload.py restore <run-dir> [--all]

<run-dir> is dev/<slug>/offload/<run>/ inside a git repo. Claude writes
brief.md there first. qwen writes report.md there.

start    starts the run and waits until it ends. One run goes on each server,
         vllm and strata, so 2 at once on this machine; vllm first when both
         are free. A 3rd waits in ~/.cache/dev-offload/ for a free slot and
         says QWEN BUSY. The snapshot is taken when the run gets its slot. There is no time limit
         unless --timeout is given, like 2h: then omp stops the run after that
         long. An agent runs `start` as a background shell and ends its turn:
         it is woken once, when the run ends, and pays nothing while qwen works.
wait     waits until a started run ends, then prints the exit code, the omp
         session to resume, the whole run's speed and qwen's report. For
         picking a run back up too.
queue    each server's run, and the runs waiting for a slot, on this machine.
status   the statusline's qwen lines: one per server while a run goes or
         waits, with elapsed, files and ETA, the model turn, context and
         tok/s, and QWEN BUSY for each run that waits. Nothing when no run
         goes. ~/.claude/statusline.sh runs it every 5 seconds.
check    the free checks: same branch, HEAD, stash and remote ref of that
         branch in the repo and its submodules, no protected file touched, and whether Claude's
         deep pass is due (.claude/risky.md). Counts as qwen's only the files
         its omp session edited or wrote, plus the brief's `## Files you may
         change`; other files that changed during the run are listed as OTHER.
diff     only what qwen changed, as a unified diff against the snapshot.
restore  puts every protected file qwen touched back the way it was; with
         --all, every file it touched, for a report-only run.

Never runs a git command that writes. omp's own settings are never changed:
the git block is passed with `omp --config offload-omp.yml` for each run, and
omp runs with no git or GitHub credentials in its environment.
"""
import argparse
import fcntl
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import changes as ch  # noqa: E402  the shared snapshot and diff

RULES = HERE / "offload-worker-rules.md"
OVERLAY = HERE / "offload-omp.yml"
RISKY_FILE = ".claude/risky.md"
# One run per server, so 2 at once: on 2026-11-05, 8 runs on one server each went 5-6 times
# slower and all hit the old 60-minute cap ("Deadline exceeded"). Both free → vllm first, for
# its 500k context against strata's 262k, and strata cuts each reply at 32k tokens.
PROVIDERS = {"vllm": "vllm/qwen3.8-flash-next", "strata": "strata/qwen3.8-flash-next-iq3_s"}
SLOTS = len(PROVIDERS)
QUEUE = pathlib.Path(os.environ.get("OFFLOAD_QUEUE_DIR") or pathlib.Path.home() / ".cache" / "dev-offload")  # tests set their own

# Specs, tests and instructions are Claude's. qwen reads them and never writes them.
PROTECTED = [
    "test/*", "tests/*", "*/test/*", "*/tests/*",
    "test_*.py", "*/test_*.py", "*_test.py", "conftest.py", "*/conftest.py",
    "*.test.*", "*.spec.*", "e2e/*", "*/e2e/*",
    "openspec/*", "*/openspec/*", "plan/*", "dev/*",
    "README.md", "*/README.md", "docs/*", "*/docs/*",
    "DESIGN.md", "*/DESIGN.md", "CONTEXT.md", "*/CONTEXT.md",
    "CLAUDE.md", "*/CLAUDE.md", "AGENTS.md", "*/AGENTS.md",
    ".claude/*", "*/.claude/*",
]

# What omp runs without, so a push from inside a run has nothing to sign in with.
# Apple's git keeps its keychain helper in the system config, hence NOSYSTEM.
NO_CREDENTIALS = ["env", "-u", "SSH_AUTH_SOCK", "-u", "SSH_ASKPASS", "-u", "GIT_ASKPASS",
                  "-u", "GH_TOKEN", "-u", "GITHUB_TOKEN",
                  "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_NOSYSTEM=1", "GIT_TERMINAL_PROMPT=0"]


def risky(root):
    """Sections of .claude/risky.md: Claude only, Deep pass, Patterns."""
    f = root / RISKY_FILE
    if not f.exists():
        return None
    sections, cur = {}, None
    for line in f.read_text().splitlines():
        if line.startswith("## "):
            cur = line[3:].strip().lower()
            sections[cur] = []
        elif cur and line.lstrip().startswith("- "):
            m = re.search(r"`([^`]+)`", line)
            if m:
                sections[cur].append(m.group(1))
    return {"claude only": sections.get("claude only", []),
            "deep pass": sections.get("deep pass", []),
            "patterns": sections.get("patterns", [])}


def matches(rel, globs):
    """True when `rel` is one of the paths or folders in `globs`."""
    for g in globs:
        g = g.rstrip("/")
        if ch.fnmatch.fnmatch(rel, g) or ch.fnmatch.fnmatch(rel, g + "/*") or rel == g:
            return True
    return False


def omp_session(root, since, run):
    """The omp session this run wrote: started in `root` after `since`, asked for `run`'s report.

    The report path tells apart runs that go at once in one repo; it is in the first message.
    """
    best, ask = None, f"{run.resolve().relative_to(root.resolve())}/report.md"
    for f in pathlib.Path.home().glob(".omp/agent/sessions/*/*.jsonl"):
        if f.stat().st_mtime < since:
            continue
        try:
            with open(f, errors="replace") as fh:
                head = [line for _, line in zip(range(12), fh)]
            d = next(json.loads(line) for line in head if '"type":"session"' in line)
        except (StopIteration, ValueError, OSError):
            continue
        if ask not in "".join(head):
            continue
        # resolved, since omp writes /tmp/… where the run says /private/tmp/… on macOS
        if d.get("cwd") and pathlib.Path(d["cwd"]).resolve() == root.resolve() and ts(d.get("timestamp")) >= since - 5:
            if best is None or f.stat().st_mtime > best.stat().st_mtime:
                best = f
    return best


def ts(s):
    """An ISO time as seconds, or 0 when it does not parse."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0


def cmd_start(a):
    """Queue the run in the background, then wait."""
    run = pathlib.Path(a.run).resolve()
    if not (run / "brief.md").exists():
        sys.exit(f"write {run}/brief.md first")
    if not shutil.which("omp"):
        sys.exit("omp is not on PATH")
    root = ch.repo_root(run)
    ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", str(run / "brief.md")]).returncode == 0
    if not ignored:
        gi = root / ".gitignore"
        text = gi.read_text() if gi.exists() else ""
        gi.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "/dev/\n")
        print("added /dev/ to .gitignore")
    for stale in ("exit_code", "report.md", "omp.log", "session.txt", "queued", "started", "snapshot.json",
                  "progress.md", "server"):
        (run / stale).unlink(missing_ok=True)
    (QUEUE / "queue").mkdir(parents=True, exist_ok=True)
    ticket = QUEUE / "queue" / f"{time.time_ns()}-{os.getpid()}"
    ticket.write_text(str(run) + "\n")
    (run / "queued").write_text(ticket.name + "\n")
    flag = busy(run, ticket)
    runner = shlex.join([sys.executable, str(pathlib.Path(__file__).resolve()), "_run", str(run),
                         *(["--timeout", a.timeout] if a.timeout else []), "--ticket", str(ticket)])
    # sh starts the run and exits, so the run belongs to no shell: on 2026-11-05 Claude Code
    # killed an agent's waiting shell and the qwen run under it died, 9 edits in.
    out = subprocess.run(["/bin/sh", "-c", f"{runner} </dev/null >{shlex.quote(str(run / 'launch.log'))} 2>&1 & echo $!"],
                         capture_output=True, text=True, start_new_session=True).stdout.strip()
    (run / "pid").write_text(out)
    print(flag or f"STARTED: background pid {out}, output in {run.relative_to(root)}/omp.log", flush=True)
    cmd_wait(a)


def waiting():
    """The queue tickets whose background process is still alive, oldest first; dead ones are dropped."""
    out = []
    for t in sorted((QUEUE / "queue").glob("*")) if (QUEUE / "queue").exists() else []:
        pid_file = pathlib.Path(t.read_text().strip()) / "pid"
        try:
            os.kill(int(pid_file.read_text()), 0)
        except FileNotFoundError:
            pass  # start writes the pid right after the ticket
        except (ValueError, ProcessLookupError, PermissionError):
            t.unlink(missing_ok=True)
            continue
        out.append(t)
    return out


def older(ticket):
    """How many live runs were queued before `ticket`."""
    return sum(1 for t in waiting() if t.name < ticket.name)


def running():
    """The run that holds each server's slot now, like {"vllm": <run dir>}; a free server is left out."""
    out = {}
    for provider in PROVIDERS:
        f = QUEUE / f"running-{provider}"
        if not f.exists():
            continue
        try:
            with open(QUEUE / f"slot-{provider}.lock", "a") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
        except BlockingIOError:
            out[provider] = pathlib.Path(f.read_text().strip())
    return out


def waited(ticket):
    """How long the run of `ticket` has waited, like 4m 12s."""
    return clock(time.time() - int(ticket.name.split("-")[0]) / 1e9)


def busy(run, ticket):
    """The QWEN BUSY flag for a run that waits because every slot is taken, or None when it gets one."""
    taken, ahead = running(), older(ticket)
    if len(taken) + ahead < SLOTS:
        return None
    names = ", ".join(f"{p} {label(r)}" for p, r in taken.items())
    return (f"QWEN BUSY: {label(run)} has waited {waited(ticket)} for a slot · "
            f"{len(taken)} of {SLOTS} runs going ({names}) · {ahead} more waiting ahead of it")


def take_slot(ticket):
    """Wait for a free server, oldest run first; the server, like vllm, and the locked file that holds it."""
    while True:
        if not older(ticket):
            for provider in PROVIDERS:
                fh = open(QUEUE / f"slot-{provider}.lock", "a")
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return provider, fh
                except BlockingIOError:
                    fh.close()
        time.sleep(2)


def cmd_run(a):
    """The background half of start: wait for a slot, snapshot, run omp, write exit_code."""
    run = pathlib.Path(a.run).resolve()
    ticket = pathlib.Path(a.ticket)
    slot, lock = take_slot(ticket)
    with lock:
        try:
            ticket.unlink(missing_ok=True)
            (run / "queued").unlink(missing_ok=True)
            (QUEUE / f"running-{slot}").write_text(str(run) + "\n")
            (run / "server").write_text(slot + "\n")
            root = ch.repo_root(run)
            ch.snapshot(root, run, {"brief": ch.sha(run / "brief.md")})
            (run / "started").write_text(f"{time.time()}\n")
            rel = run.relative_to(root)
            message = f"Your brief is attached. Do it, then write your report to {rel}/report.md."
            # No limit unless asked: a 60-minute cap cut step 39 off with 2 of 7 files to go.
            limit = ["--max-time", a.timeout] if a.timeout else []
            # xhigh is the top level the model's template knows, on both servers (~/.omp/agent/models.yml)
            omp = [*NO_CREDENTIALS, "omp", "-p", "--model", PROVIDERS[slot], "--thinking", "xhigh", "--no-title", *limit,
                   "--config", str(OVERLAY), "--append-system-prompt", str(RULES),
                   message, f"@{run / 'brief.md'}"]
            (run / "cmd.sh").write_text("#!/bin/bash\n" + f"cd {shlex.quote(str(root))}\n" + shlex.join(omp) + "\n")
            with open(run / "omp.log", "w") as out:
                code = subprocess.run(omp, cwd=root, stdout=out, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL).returncode
        except Exception as e:  # the run must always end with an exit_code, or `wait` waits forever
            print(f"run failed before omp finished: {e}", file=sys.stderr)
            code = 98
        finally:  # before the slot is let go, so the next run's file is never the one removed
            (QUEUE / f"running-{slot}").unlink(missing_ok=True)
        (run / "exit_code").write_text(f"{code}\n")


def cmd_queue(a):
    """List each server's run, then the runs waiting, oldest first."""
    taken = running()
    print(f"RUNNING: {len(taken)} of {SLOTS}")
    for p in PROVIDERS:
        print(f"  {p:6} {taken.get(p, 'free')}")
    for t in waiting():
        print(f"QUEUED:  {t.read_text().strip()}")


def alive(run):
    """True while the run's background process is still there."""
    try:
        os.kill(int((run / "pid").read_text()), 0)
        return True
    except FileNotFoundError:
        return True  # start writes the pid right after it launches the process
    except (ValueError, ProcessLookupError, PermissionError):
        return False


def cmd_wait(a):
    """Wait until the run ends, then print the exit code, the session, the whole run's speed and the report."""
    run = pathlib.Path(a.run).resolve()
    done = run / "exit_code"
    while not done.exists():
        if not alive(run):
            time.sleep(2)  # the run may have written exit_code just before it ended
            if not done.exists():
                print("STATUS: stopped without an exit code; its background process is gone. Start it again.")
                return
        time.sleep(5)
    code = done.read_text().strip()
    print(f"STATUS: exited {code}")
    snap_file = run / "snapshot.json"
    if snap_file.exists():
        snap = json.loads(snap_file.read_text())
        session = omp_session(pathlib.Path(snap["root"]), snap["time"], run)
        if session:
            (run / "session.txt").write_text(str(session) + "\n")
            print(f"SESSION: omp --resume {shlex.quote(str(session))}")
            # once at the end, in place of the 5-minute watch's table
            rows, model, _ = turns(session)
            started, _ = run_times(run)
            if rows and started:
                print(f"--- speed, the whole run on {model}")
                print("| prefill tok/s | decode tok/s | tokens out | thinking | cache hit | model turns | model busy |")
                print("|---|---|---|---|---|---|---|")
                print("| " + " | ".join(speeds(rows, done.stat().st_mtime - started)) + " |")
    report = run / "report.md"
    if report.exists():
        print("--- report.md")
        print("\n".join(report.read_text(errors="replace").splitlines()[:40]))
    else:
        print("--- no report.md. Last lines of omp.log:")
        log = run / "omp.log"
        if log.exists():
            print("\n".join(log.read_text(errors="replace").splitlines()[-15:]))


def brief_files(run):
    """The paths under the brief's `## Files you may change`, with `{a,b}.swift` opened up into one path each."""
    text = (run / "brief.md").read_text(errors="replace")
    m = re.search(r"^## Files you may change\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return [p for g in re.findall(r"`([^`]+)`", m.group(1)) for p in braces(g)] if m else []


def braces(path):
    """`Sources/{Database,LogTailer}.swift` as its two paths; fnmatch cannot read braces."""
    m = re.search(r"\{([^{}]*,[^{}]*)\}", path)
    if not m:
        return [path]
    return [p for alt in m.group(1).split(",") for p in braces(path[:m.start()] + alt + path[m.end():])]


def omp_written(run, root, snap):
    """Every file the run's omp session edited or wrote, relative to `root`; None when the session is not found."""
    saved = run / "session.txt"
    session = pathlib.Path(saved.read_text().strip()) if saved.exists() else omp_session(root, snap["time"], run)
    if not session or not session.exists():
        return None
    return session_writes(session, root)


def session_writes(session, root):
    """Every file an omp session edited or wrote, relative to `root`."""
    files = set()

    def walk(x):
        if isinstance(x, dict):
            if x.get("type") == "toolCall" and x.get("name") in ("edit", "write", "multi_edit") \
                    and isinstance(x.get("arguments"), dict) and x["arguments"].get("path"):
                p = pathlib.Path(x["arguments"]["path"])
                p = (p if p.is_absolute() else root / p).resolve()
                try:
                    files.add(str(p.relative_to(root.resolve())))
                except ValueError:
                    pass
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    with open(session, errors="replace") as fh:
        for line in fh:
            try:
                walk(json.loads(line))
            except ValueError:
                continue
    return files


def split_changes(run, root, snap):
    """(qwen's changes, other changes): qwen's are the files its omp session edited or the brief lets it change."""
    changed = ch.changes(root, snap)
    written = omp_written(run, root, snap)
    if written is None:
        return changed, []
    allowed = brief_files(run)
    mine = [(rel, kind) for rel, kind in changed if rel in written or matches(rel, allowed)]
    return mine, [c for c in changed if c not in mine]


def repo_checks(name, path, state):
    """Print one repo's branch, HEAD, stash and remote checks; True when something moved."""
    now = ch.repo_state(path)
    tag = f" [{name}]" if name else ""
    print(f"BRANCH{tag}: {'ok' if now['branch'] == state['branch'] else 'CHANGED'} ({state['branch']} -> {now['branch']})")
    print(f"HEAD{tag}: {'ok' if now['head'] == state['head'] else 'CHANGED'}")
    print(f"STASH{tag}: {'ok' if now['stash'] == state['stash'] else 'CHANGED'}")
    bad = now["branch"] != state["branch"] or now["head"] != state["head"] or now["stash"] != state["stash"]
    if "remotes" in state:
        moved = sorted(r for r in set(now["remotes"]) | set(state["remotes"])
                       if now["remotes"].get(r) != state["remotes"].get(r))
        # Only the branch the run was on counts: a fetch by another session moves the
        # other refs, like origin/dev during the steps 40-41 run on 2026-11-05.
        pushed = [r for r in moved if state["branch"] and r.endswith("/" + state["branch"])]
        print(f"REMOTES{tag}: {'PUSHED ' + ', '.join(pushed) if pushed else 'ok'}"
              + (f" ({len(moved) - len(pushed)} other ref(s) fetched, not counted)" if len(moved) > len(pushed) else ""))
        bad |= bool(pushed)
    else:
        print(f"REMOTES{tag}: not recorded in this snapshot")
    return bad


def cmd_check(a):
    """Print the free checks, then PASS or FAIL."""
    run, root, snap = ch.load(a.run)
    bad = repo_checks("", root, snap)
    for sub, state in snap.get("repos", {}).items():
        bad |= repo_checks(sub, root / sub, state)
    if ch.sha(run / "brief.md") != snap.get("brief"):
        print("BRIEF: CHANGED by the run")
        bad = True
    lists = risky(root)
    claude_only = lists["claude only"] if lists else []
    changed, other = split_changes(run, root, snap)
    print(f"CHANGED: {len(changed)} file(s)")
    hits, protected = [], []
    for rel, kind in changed:
        prot = matches(rel, PROTECTED) or matches(rel, claude_only)
        print(f"  {kind:8} {rel}{'   <- PROTECTED' if prot else ''}")
        if prot:
            protected.append(rel)
            continue
        if lists is None:
            continue
        if matches(rel, lists["deep pass"]):
            hits.append(f"{rel}: risky path")
        if kind != "deleted" and lists["patterns"] and not ch.is_binary(root / rel):
            new = (root / rel).read_text(errors="replace")
            for n, line in ch.added_lines(ch.before_text(root, run, rel, snap), new):
                for pat in lists["patterns"]:
                    if pat in line:
                        hits.append(f"{rel}:{n}: `{pat}`")
    if protected:
        bad = True
        print(f"PROTECTED: {len(protected)} touched. Undo them with `offload.py restore {run}`.")
    else:
        print("PROTECTED: ok")
    if other:
        print(f"OTHER: {len(other)} file(s) changed during the run that qwen's session did not edit and the brief "
              "does not list. Another agent, or qwen through a shell command: read them, they are not counted.")
        for rel, kind in other[:30]:
            print(f"  {kind:8} {rel}")
    if lists is None:
        print(f"DEEP PASS: yes, this repo has no {RISKY_FILE}")
    elif hits:
        print(f"DEEP PASS: yes, {len(hits)} hit(s)")
        for h in hits[:30]:
            print(f"  {h}")
    else:
        print("DEEP PASS: no")
    report = run / "report.md"
    status = "missing"
    if report.exists():
        m = re.search(r"STATUS:\s*(\w+)", report.read_text(errors="replace"))
        status = m.group(1) if m else "unreadable"
    print(f"REPORT: {status}")
    print(f"RESULT: {'FAIL' if bad or status != 'done' else 'PASS'}")


def cmd_diff(a):
    """Print only what qwen changed."""
    run, root, snap = ch.load(a.run)
    mine, _ = split_changes(run, root, snap)
    out = []
    for rel, kind in mine:
        if ch.is_binary(root / rel) or ch.is_binary(run / "before" / rel):
            out.append(f"Binary file {rel} {kind}\n")
            continue
        old = ch.before_text(root, run, rel, snap) if kind != "added" else ""
        new = (root / rel).read_text(errors="replace") if kind != "deleted" else ""
        out.extend(ch.difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                           fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        if new and not new.endswith("\n"):
            out.append("\n")
    sys.stdout.write("".join(out))


def cmd_restore(a):
    """Put every protected file qwen touched back, or with --all every file it touched."""
    run, root, snap = ch.load(a.run)
    lists = risky(root)
    claude_only = lists["claude only"] if lists else []
    n = 0
    mine, _ = split_changes(run, root, snap)
    for rel, kind in mine:
        if not a.all and not (matches(rel, PROTECTED) or matches(rel, claude_only)):
            continue
        p = root / rel
        copy = run / "before" / rel
        if kind == "added":
            p.unlink(missing_ok=True)
            print(f"removed  {rel}")
        elif copy.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(copy, p)
            print(f"restored {rel}")
        else:
            t = ch.snapshot_head_text(root, rel, snap)
            if t is None:
                print(f"CANNOT restore {rel}: no copy")
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t)
            print(f"restored {rel}")
        n += 1
    print(f"{n} file(s) put back")


def clock(secs):
    """Seconds as 1h 05m, 25m 10s or 40s."""
    secs = int(max(secs, 0))
    h, m, s = secs // 3600, secs % 3600 // 60, secs % 60
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def kilo(n):
    """A token count as 950, 12.3k, 500k or 1.2M."""
    for size, unit in ((1e6, "M"), (1e3, "k")):
        if n >= size:
            return f"{n / size:.1f}".removesuffix(".0") + unit
    return f"{n:.0f}"


def turns(session):
    """qwen's finished model turns in an omp session, its model like vllm/qwen3.8-flash-next, and its last message."""
    rows, model, last = [], None, None
    with open(session, errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue  # omp may be halfway through writing the last line
            if d.get("type") == "model_change":
                model = d.get("model")
            m = d.get("message")
            if d.get("type") != "message" or not isinstance(m, dict):
                continue
            content = m.get("content") if isinstance(m.get("content"), list) else []
            calls = [c.get("name") for c in content if isinstance(c, dict) and c.get("type") == "toolCall"]
            last = (m.get("role"), ts(d.get("timestamp")), calls)
            u = m.get("usage")
            if m.get("role") != "assistant" or not isinstance(u, dict):
                continue
            ttft = (m.get("ttft") or 0) / 1000
            prompt = (m.get("contextSnapshot") or {}).get("promptTokens") or u.get("input", 0) + u.get("cacheRead", 0)
            rows.append({"end": ts(d.get("timestamp")), "new": u.get("input", 0), "cached": u.get("cacheRead", 0),
                         "out": u.get("output", 0), "think": u.get("reasoningTokens") or 0, "ttft": ttft,
                         "decode": max((m.get("duration") or 0) / 1000 - ttft, 0),
                         "context": prompt + u.get("output", 0)})
    return rows, model, last


def speeds(rows, span):
    """The speed table's cells for some turns: prefill, decode, tokens out, thinking, cache hit, turns, model busy."""
    if not rows:
        return ["-"] * 7
    new, cached, out, think = (sum(r[f] for r in rows) for f in ("new", "cached", "out", "think"))
    ttft, decode = sum(r["ttft"] for r in rows), sum(r["decode"] for r in rows)
    return [f"{new / ttft:,.0f}" if ttft else "-", f"{out / decode:.1f}" if decode else "-", kilo(out),
            f"{think / out:.0%}" if out else "-", f"{cached / (new + cached):.0%}" if new + cached else "-",
            str(len(rows)), f"{min((ttft + decode) / span, 1):.0%}" if span else "-"]


def http(url, key, timeout=5):
    """The body at `url`, or None when it does not answer in `timeout` seconds."""
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode(errors="replace")
    except Exception:
        return None


def model_server(model, timeout=5, window=True):
    """omp's base URL, API key, model name and context window for `model`, like vllm/qwen3.8-flash-next.

    window=False skips asking the server for the context window."""
    provider, _, name = (model or "").partition("/")
    try:
        import yaml
        conf = yaml.safe_load((pathlib.Path.home() / ".omp/agent/models.yml").read_text())["providers"][provider]
    except Exception:
        return None
    key = conf.get("apiKey")
    key = os.environ.get(key, key) if key else None  # omp takes an env var name or the key itself
    base = (conf.get("baseUrl") or "").rstrip("/")
    try:  # vLLM says max_model_len, strata meta.n_ctx
        window = next(d.get("max_model_len") or (d.get("meta") or {}).get("n_ctx")
                      for d in json.loads(http(base + "/models", key, timeout))["data"] if d["id"] == name) if window else None
    except Exception:
        window = None
    return {"base": base, "key": key, "name": name, "window": window}


def run_times(run):
    """When the run started and its snapshot, or (None, None) before its turn has come."""
    snap_file = run / "snapshot.json"
    if not snap_file.exists():
        return None, None
    snap = json.loads(snap_file.read_text())
    started = run / "started"
    return (float(started.read_text()) if started.exists() else snap["time"]), snap


def label(run):
    """The repo's folder name and the run, like `tg-spark-tailscale-proxy/step-1`, from <repo>/dev/<slug>/offload/<run>.

    The run's name too, since 2 runs go at once, often from one repo.
    """
    return f"{run.parents[3].name}/{run.name}"


# The statusline runs `status` every 5 seconds in every Claude Code session, so each server's /metrics
# is fetched at most every 4 seconds over all of them, and a run's omp session is looked up once.
STATUS_CACHE = QUEUE / "status.json"
GREEN, DIM, RED, YELLOW, RESET = "\x1b[32m", "\x1b[2m", "\x1b[91m", "\x1b[1;33m", "\x1b[0m"


def read_cache():
    """status.json: each server's last numbers, each model's context window and each run's omp session."""
    try:
        return json.loads(STATUS_CACHE.read_text())
    except (OSError, ValueError):
        return {}


def write_cache(cache):
    """Write status.json whole, so a statusline in another session never reads half of it."""
    tmp = STATUS_CACHE.with_name(f"status.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(cache))
        tmp.replace(STATUS_CACHE)
    except OSError:
        tmp.unlink(missing_ok=True)


def server_live(provider, old):
    """The server's numbers now, like {"t": …, "ok": True, "tok_s": 41.0}, or `old` when it is under 4 seconds old.

    strata's /metrics is JSON with a "live" block: reading the prompt (prompt_read of prompt_total) or
    generating (tok_s). vLLM's is Prometheus: tok/s comes from its token counter against the last look.
    """
    now = time.time()
    if now - old.get("t", 0) < 4:
        return old
    srv = model_server(PROVIDERS[provider], timeout=1.5, window=False)
    text = http(re.sub(r"/v1$", "", srv["base"]) + "/metrics", srv["key"], timeout=1.5) if srv else None
    new = {"t": now, "ok": bool(text), "down_since": None if text else (old.get("down_since") or now)}
    if not text:
        return new
    if text.lstrip().startswith("{"):
        live = json.loads(text).get("live") or {}
        if live.get("state") == "reading":
            new["reading"] = [live.get("prompt_read") or 0, live.get("prompt_total") or live.get("prompt_tokens") or 0]
            new["tok_s"] = live.get("prefill_tok_s_mean")
        elif live.get("state") == "generating":
            new["tok_s"] = live.get("tok_s")
        return new
    gen = sum(float(m.group(1)) for m in re.finditer(
        rf'^vllm:generation_tokens_total\{{[^}}]*model_name="{re.escape(srv["name"])}"[^}}]*\}} (\S+)$', text, re.M))
    new["gen"] = gen
    if old.get("gen") is not None and 0 < now - old["t"] < 60:
        new["tok_s"] = max(gen - old["gen"], 0) / (now - old["t"])
    return new


def run_cells(provider, run, live, cache, now):
    """One run's statusline cells: server, run, elapsed, files and ETA, what it does, context, speed."""
    head = f"qwen {provider:<6} {GREEN}●{RESET}"
    started, snap = run_times(run)
    if started is None:
        return [head, label(run), "", "omp is starting", "", "", ""]
    root = pathlib.Path(snap["root"])
    sessions = cache.setdefault("sessions", {})
    session = sessions.get(str(run))
    if not session or not pathlib.Path(session).exists():
        found = omp_session(root, snap["time"], run)
        session = sessions[str(run)] = str(found) if found else None
    elapsed = clock(now - started)
    if not live.get("ok", True):
        down = clock(now - (live.get("down_since") or now))
        return [f"qwen {provider:<6} {RED}✕{RESET}", label(run), elapsed, f"/metrics not answering for {down}", "", "", ""]
    if not session:
        return [head, label(run), elapsed, "", "omp is starting, no model turn yet", "", ""]
    rows, _, last = turns(session)
    allowed = brief_files(run)
    done = sum(1 for f in allowed if any(matches(w, [f]) for w in session_writes(pathlib.Path(session), root)))
    if not allowed:
        files = "the brief lists no files"
    elif 0 < done < len(allowed):
        files = f"files {done}/{len(allowed)} · ETA ~{clock((now - started) / done * (len(allowed) - done))}"
    else:
        files = f"files {done}/{len(allowed)}"
    role, at, calls = last or (None, started, [])
    if role == "assistant" and calls:
        doing = f"turn {len(rows)} · {', '.join(calls[:2])} {clock(now - at)}"
    elif role == "assistant":
        doing = "done, omp is closing"
    elif live.get("reading"):  # strata counts the prompt read in blocks of 16k, so 0 until the first one
        read, total = live["reading"]
        doing = f"turn {len(rows) + 1} · reading" + (f" {read / total:.0%}" if read and total else "")
    else:
        doing = f"turn {len(rows) + 1} · model {clock(now - at)}"
    window = cache.setdefault("windows", {}).get(provider)
    if window is None:
        srv = model_server(PROVIDERS[provider], timeout=1.5)
        window = cache["windows"][provider] = srv and srv["window"]
    ctx = rows[-1]["context"] if rows else None
    context = "" if ctx is None else f"ctx {kilo(ctx)}/{kilo(window)}" if window else f"ctx {kilo(ctx)}"
    speed = f"{live['tok_s']:,.0f} tok/s" if live.get("tok_s") else ""
    return [head, label(run), elapsed, files, doing, context, speed]


def cmd_status(a):
    """The statusline's qwen lines, or nothing when no run goes or waits."""
    import concurrent.futures as cf
    now = time.time()
    taken, queued = running(), waiting()
    if not taken and not queued:
        return
    cache = read_cache()
    servers = cache.setdefault("servers", {})
    with cf.ThreadPoolExecutor(len(PROVIDERS)) as ex:
        looks = {p: ex.submit(server_live, p, servers.get(p, {})) for p in taken}
        for p, f in looks.items():
            servers[p] = f.result()
    rows = []
    for p in PROVIDERS:
        if p in taken:
            try:
                rows.append(run_cells(p, taken[p], servers[p], cache, now))
            except Exception as e:  # one bad read must not blank the statusline
                rows.append([f"qwen {p:<6} {GREEN}●{RESET}", label(taken[p]), "", f"cannot read it this time ({e})"[:60],
                             "", "", ""])
        else:
            rows.append([f"qwen {p:<6} {DIM}○ free{RESET}"] + [""] * 6)
    live_runs = set(map(str, taken.values()))
    cache["sessions"] = {r: s for r, s in cache.get("sessions", {}).items() if r in live_runs}
    write_cache(cache)
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        if not r[1]:
            print(r[0])
            continue
        name = f"{r[1]:<{widths[1]}} {r[2]:>{widths[2]}}"
        rest = [f"{c:<{widths[i]}}" for i, c in enumerate(r[3:], 3) if widths[i]]
        print(f"{r[0]} {name} │ " + " │ ".join(rest).rstrip(" │"))
    for t in queued:
        run = pathlib.Path(t.read_text().strip())
        if busy(run, t):
            ahead = older(t)
            print(f"{YELLOW}QWEN BUSY{RESET}  {label(run)} has waited {waited(t)} for a slot · "
                  + (" and ".join(taken) + " both taken" if len(taken) == SLOTS else f"{ahead} ahead of it"))


def main():
    """Run one of the commands."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("run")
    s.add_argument("--timeout", default=None, help="stop the run after this long, like 2h; no limit by default")
    sub.add_parser("wait").add_argument("run")
    for name in ("check", "diff"):
        sub.add_parser(name).add_argument("run")
    r = sub.add_parser("restore")
    r.add_argument("run")
    r.add_argument("--all", action="store_true", help="every changed file, for a report-only run")
    sub.add_parser("queue")
    sub.add_parser("status")
    b = sub.add_parser("_run")  # the background half of start; not for direct use
    b.add_argument("run")
    b.add_argument("--timeout", default=None)
    b.add_argument("--ticket", required=True)
    a = ap.parse_args()
    {"start": cmd_start, "wait": cmd_wait, "status": cmd_status, "check": cmd_check, "diff": cmd_diff,
     "restore": cmd_restore, "queue": cmd_queue, "_run": cmd_run}[a.cmd](a)


if __name__ == "__main__":
    main()
