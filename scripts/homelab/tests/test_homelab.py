"""compromise-probe.sh only reads, and kuma_outages.py groups the down and slow checks of every monitor into windows."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import kuma_outages  # noqa: E402

PROBE = HERE / "compromise-probe.sh"

WRITES = [
    r"\brm\b", r"\bmv\b", r"\bcp\b", r"\btee\b", r"\btouch\b", r"\bmkdir\b", r"\bsed\s+-i", r"\bchmod\b",
    r"\bchown\b", r"\bkill\b", r"\bpkill\b", r"(^\s*|[;&|]\s+)(\$SUDO\s+|sudo\s+)?(reboot|shutdown|poweroff)\b", r"\bdd\b", r"\buseradd\b",
    r"\busermod\b", r"\bmount\s", r"\bapt(-get)?\s+(update|install|upgrade|remove|purge|autoremove)",
    r"\bsystemctl\s+(start|stop|restart|reload|enable|disable|mask)",
    r"\$DOCKER\s+(run|exec|rm|rmi|stop|start|restart|kill|pull|compose|update|cp|commit)\b",
    r"\bdocker\s+(run|exec|rm|rmi|stop|start|restart|kill|pull|compose|update|cp|commit)\b",
    r"\biptables\s+-[ADIFNXP]", r"\bcrontab\s+-[eri]\b",
]
# a > that is not 2>/dev/null, 1>/dev/null or 2>&1 writes a file
REDIRECT = re.compile(r">(?!\s*(/dev/null|&[12]))")


def probe_lines() -> list[tuple[int, str]]:
    lines = PROBE.read_text().splitlines()
    return [(i, line) for i, line in enumerate(lines, 1) if not line.lstrip().startswith("#")]


def test_probe_runs_no_command_that_writes():
    found = [f"{i}: {line.strip()}" for i, line in probe_lines() for w in WRITES if re.search(w, line)]
    assert found == []


def test_probe_writes_no_file_through_a_redirect():
    found = [f"{i}: {line.strip()}" for i, line in probe_lines() if REDIRECT.search(line)]
    assert found == []


def test_probe_is_valid_bash():
    assert subprocess.run(["bash", "-n", str(PROBE)]).returncode == 0


def beat(time: str, status: int = 1, ping: int | None = 700) -> dict:
    return {"time": time, "status": status, "ping": ping if status == 1 else None}


def test_downs_of_two_monitors_a_minute_apart_make_one_window():
    names = {"1": "Immich", "2": "Jellyfin", "3": "Actual Budget"}
    beats = {
        "1": [beat("2026-12-03 01:50:31"), beat("2026-12-03 01:51:31", 0), beat("2026-12-03 01:52:31"),
              beat("2026-12-03 02:10:31", 0)],
        "2": [beat("2026-12-03 01:50:51"), beat("2026-12-03 01:52:51", ping=36822), beat("2026-12-03 01:53:51")],
        "3": [beat("2026-12-03 01:50:56", 0), beat("2026-12-03 01:51:56", 0)],
    }
    result = kuma_outages.outages(names, beats)
    assert result["always_down"] == ["Actual Budget"]
    assert result["normal_ms"] == 700
    assert result["windows"] == [
        {"start": "2026-12-03 01:51:31Z", "end": "2026-12-03 01:52:51Z", "down": ["Immich"], "slow": ["Jellyfin"]},
        {"start": "2026-12-03 02:10:31Z", "end": "2026-12-03 02:10:31Z", "down": ["Immich"], "slow": []},
    ]


def test_no_outage_gives_no_window():
    result = kuma_outages.outages({"1": "Immich"}, {"1": [beat("2026-12-03 01:50:31"), beat("2026-12-03 01:51:31")]})
    assert result["windows"] == []
    assert result["always_down"] == []


def test_a_bad_url_is_an_error_not_a_crash(capsys):
    assert kuma_outages.main(["kuma_outages.py", "https://example.com/no-status-page"]) == 1
    assert "error" in capsys.readouterr().out
