---
name: uptime-check
description: "Find out why Uptime Kuma keeps sending Down/Up alerts for homelab services: reads the Kuma status page for the outage windows, checks in the reverse proxy's access logs whether Kuma's requests reached home, and when they did not, runs a 10-minute two-way network test that names where they get lost: the app, the proxy, the home internet, the ISP's route or the Kuma host. Read-only on every machine; writes only report/<date>-uptime-alerts.md in the current folder. Triggers on /homelab:uptime-check, 'uptime alerts', 'random down alerts', 'why are my monitors flapping'."
argument-hint: "[path to homelab-map.md, ./homelab-map.md by default]"
---

# Uptime check

Answers one question: when Kuma says Down, where did the request get lost?

## HARD GATE — read only, on every machine

| Allowed | Forbidden |
|---|---|
| `ps`, `ss`, `cat`, `grep`, `zcat -f` of logs | `apt update/install/upgrade` |
| `journalctl`, `dmesg` through `sudo -n` | `systemctl start/stop/restart` |
| `docker ps/logs/inspect/top/stats --no-stream` | `docker run/exec/restart/stop/rm/pull` |
| `curl` GET, `ping`, `mtr`, `nc -z`, `dig` | editing any file or setting |
| the scripts in `~/.claude/scripts/homelab/` | `kill`, reboot, mount, firewall rules |

- SSH is always `ssh -o BatchMode=yes -o ConnectTimeout=10 <user>@<ip> '<command>'`. Never type or ask for a password, never answer a host-key prompt.
- When a check would change something, do not run it. Say in one line what the user could run.
- Proposing a fix is allowed. Applying one is not.

The only file this command writes is `report/<YYYY-MM-DD>-uptime-alerts.md` in the current folder.

## 1. Read the map

`$ARGUMENTS`, or `./homelab-map.md`. Take:

- each row with an IP and a user. SSH as `<user>@<ip>` only where "configured ssh key login?" is yes
- the Kuma status page URL, the link with `/status/` in it
- the Kuma host: `dig +short <status page domain>`, then `ubuntu@<that ip>`. When the key does not work, skip the Kuma-side checks and say so

## 2. Outage windows

```bash
python3 ~/.claude/scripts/homelab/kuma_outages.py <status page URL>
```

- JSON with `normal_ms` (usual answer time), `always_down` and `windows` (`start`, `end` in UTC, monitors `down` and `slow`)
- `error` → show it in one line and stop
- no windows → "Kuma saw no outage between <from> and <to>", write the report with that and stop
- `always_down` monitors are broken, not flapping: one line each in the report, with the reason from the Kuma log (`docker logs --since 1h <kuma container> 2>&1 | grep WARN`), and leave them out of the rest
- monitors on different machines down in the same window → something they share: the proxy, the home internet or the route. One monitor alone → that app

## 3. Did the requests reach home?

Find the reverse proxy: `docker ps --format '{{.Names}} {{.Image}}'` on each machine. For Nginx Proxy Manager (`jc21/nginx-proxy-manager`) the logs are in the host folder mounted at `/data`, under `logs/proxy-host-*_access.log`:

```bash
docker inspect <container> --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}'
```

A line looks like this, its time is in the proxy's own zone (`-0500`):

```
[02/Dec/2026:21:24:07 -0500] - 200 200 - GET https auth.workfor.live "/-/health/live/" [Client 168.107.64.172] [Length 15] [Gzip -] [Sent-to authentik] "Uptime-Kuma/2.5.0" "-"
```

For the 3 biggest windows, list every line from 1 minute before to 1 minute after, as time, status, host, client IP and user agent, like `grep -hE '\[02/Dec/2026:21:2[3-6]:' <logs>/proxy-host-*_access.log`.

| Kuma's requests in the window | Other visitors | Lost where |
|---|---|---|
| missing | still served | between Kuma and home |
| missing | none served | home internet or proxy |
| there, slow, 5xx or 504 | — | that app or its machine |

- that app or its machine → read the machine's load, memory, `dmesg` and the app's `docker logs --since` for the window, then go to step 5
- otherwise go to step 4

## 4. Two-way test

Run both loops at the same time, in the background, for 10 minutes. They must cover at least two of the usual gaps between windows from step 2.

From here, inside the home network:

```bash
t() { curl -s -o /dev/null --connect-timeout 10 -m 12 -w '%{time_connect}' "$1"; }
end=$((SECONDS+600)); while [ $SECONDS -lt $end ]; do
  echo "$(date -u +%T) kuma=$(t https://<status page domain>/) near=$(t https://1.1.1.1/) far=$(t https://github.com/)"
  sleep 2
done
```

From the Kuma host, the same loop with `home=$(t https://<any app domain>/)` and `control=$(t https://www.google.com/)`, and next to it:

```bash
sudo -n mtr -n -T -P 443 -r -c 300 <home public ip> || mtr -n -r -c 300 <home public ip>
```

- `time_connect` 0 means no connection in 10 seconds, above 3 means packets were lost and sent again
- then run step 2 again and keep the windows that fall inside the test
- no window inside the test → run it once more, at most twice, then say none came

| Home → near | Home → kuma, far | Kuma → control | Lost where |
|---|---|---|---|
| fails | fails | works | home link or router |
| works | fails | works | the ISP's route out |
| works | works | fails | the Kuma host's network |
| works | works | works | Kuma itself |

Name the networks on the path with `dig +short -x <hop ip>` for the mtr hops where the loss starts.

## 5. Write the report

`report/<YYYY-MM-DD>-uptime-alerts.md`, every time in the user's local zone (`date +%Z`):

1. **What happens** — plain words with one real monitor and real times, like "every minute Kuma asks immich.workfor.live/api/server/ping, the answer usually comes in 0.8 s; at 21:24 the request never reached the proxy, Kuma waited 48 s, Telegram said Down"
2. **Where it gets lost** — the verdict, then a Test | Result table with the real log file and lines
3. **When it started** — the first window, from step 2 and the proxy's older logs (`zcat -f proxy-host-*_access.log.1.gz`)
4. **Fix options** — Option | What you would see, one marked picked, like "Kuma retries = 2: blips under 3 minutes stay silent", "send the ISP the mtr", "a second Kuma on another network"
5. **Not part of the flapping** — the `always_down` monitors with their reason

Then show sections 1, 2 and 4 in chat, with the report's path.
