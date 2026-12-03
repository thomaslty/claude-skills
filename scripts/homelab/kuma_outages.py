#!/usr/bin/env python3
"""Read an Uptime Kuma status page and print its outage windows as JSON.

    python3 kuma_outages.py https://uptime.example.com/status/default

It only sends GET requests to the page's public API. Every time is UTC.
A window is a run of down or slow checks, from any monitor, less than 3 minutes apart.
A monitor that is down in 90% of its checks or more is listed in always_down, not in the windows.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timedelta

GAP = timedelta(minutes=3)


def parse(t: str) -> datetime:
    return datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S")


def outages(names: dict[str, str], beats: dict[str, list[dict]]) -> dict:
    always_down, pings, times = [], [], []
    for mid, checks in beats.items():
        if not checks:
            continue
        times += [parse(c["time"]) for c in checks]
        if sum(c["status"] == 0 for c in checks) >= 0.9 * len(checks):
            always_down.append(names.get(mid, mid))
            continue
        pings += [c["ping"] for c in checks if c["status"] == 1 and c.get("ping")]
    normal_ms = round(statistics.median(pings)) if pings else 0
    slow_ms = max(5 * normal_ms, 5000)

    events = []
    for mid, checks in beats.items():
        name = names.get(mid, mid)
        if name in always_down:
            continue
        for c in checks:
            if c["status"] == 0:
                events.append((parse(c["time"]), name, "down"))
            elif c["status"] == 1 and (c.get("ping") or 0) >= slow_ms:
                events.append((parse(c["time"]), name, "slow"))
    events.sort()

    windows: list[dict] = []
    for at, name, kind in events:
        if not windows or at - windows[-1]["end"] >= GAP:
            windows.append({"start": at, "end": at, "down": [], "slow": []})
        window = windows[-1]
        window["end"] = at
        if name not in window[kind]:
            window[kind].append(name)

    def iso(t: datetime) -> str:
        return t.strftime("%Y-%m-%d %H:%M:%SZ")

    return {
        "monitors": len(beats),
        "from": iso(min(times)) if times else None,
        "to": iso(max(times)) if times else None,
        "normal_ms": normal_ms,
        "slow_ms": slow_ms,
        "always_down": always_down,
        "windows": [{**w, "start": iso(w["start"]), "end": iso(w["end"])} for w in windows],
    }


def get(url: str, tries: int = 3) -> dict:
    """The route to Kuma may be the thing that is flapping, so a failed read is tried again 20 seconds later."""
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=30) as reply:
                return json.load(reply)
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(20)
    raise AssertionError("unreachable")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or "/status/" not in argv[1]:
        print(json.dumps({"error": "usage: kuma_outages.py https://<kuma>/status/<slug>"}))
        return 1
    base, slug = argv[1].rstrip("/").split("/status/", 1)
    try:
        page = get(f"{base}/api/status-page/{slug}")
        beats = get(f"{base}/api/status-page/heartbeat/{slug}")
    except Exception as e:  # noqa: BLE001 - any failure is reported the same way
        print(json.dumps({"error": f"cannot read {base}: {e}"}))
        return 1
    names = {str(m["id"]): m["name"] for g in page.get("publicGroupList", []) for m in g.get("monitorList", [])}
    print(json.dumps(outages(names, beats.get("heartbeatList", {})), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
