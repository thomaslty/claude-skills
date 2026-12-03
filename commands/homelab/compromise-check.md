---
name: compromise-check
description: "Check whether any homelab machine has been broken into: runs one read-only probe on every machine you can SSH into with a key (miners and odd processes, programs from /tmp or deleted files, hidden processes, unknown SSH keys and logins, new cron jobs or startup files, rootkit preload, changed system programs, odd outbound connections, risky containers), then checks which ports the internet can reach, who got answers through the reverse proxy, and which internet-facing apps have known holes. Not a scanner install or a hardening audit. Read-only on every machine; writes only threat/<date>-compromise-check.md in the current folder. Triggers on /homelab:compromise-check, 'am I hacked', 'check for malware', 'is my homelab compromised'."
argument-hint: "[path to homelab-map.md, ./homelab-map.md by default]"
---

# Compromise check

Answers one question per machine: is there a sign that someone got in?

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

The only file this command writes is `threat/<YYYY-MM-DD>-compromise-check.md` in the current folder.

## 1. Machines

From `$ARGUMENTS`, or `./homelab-map.md`:

- rows with "configured ssh key login?" yes → `<user>@<ip>`
- rows with no → "not checked: password only"
- the Kuma host: `dig +short <status page domain>`, then `ubuntu@<that ip>` when the key works

## 2. Probe every machine at the same time

```bash
ssh -o BatchMode=yes -o ConnectTimeout=10 <user>@<ip> 'bash -s' < ~/.claude/scripts/homelab/compromise-probe.sh
```

- it prints sections that start with `### `, and takes about a minute
- `sudo: no` in `host` → the root-only sections are empty: that machine was only partly checked, say so

## 3. Read each section

| Section | Sign of a break-in | Normal |
|---|---|---|
| `top-cpu`, `miners` | unknown process using CPU, xmrig, kinsing, kdevtmpfsi, random names | ffmpeg while Jellyfin plays, app sockets in `/dev/shm`, headless Chromium with a `/tmp` profile, go2rtc config in `/tmp` |
| `odd-exe` | a `host` process running from `/tmp`, `/dev/shm`, a home folder, or `(deleted)` with no update that day | `container` rows with app paths like `/app` or `/package/admin/s6`; `(deleted)` after an update in `/var/log/apt/history.log` |
| `hidden-pids`, `fake-kthreads` | any row | — |
| `outbound-host`, `outbound-containers` | `mining-pool port`, an unknown IP from a process that has no reason to call out | LAN devices, the NAS, update and API servers of the app |
| `ssh-keys` | a key whose comment the user does not know | — |
| `ssh-logins` | a login from outside the LAN and the home IP | failed attempts while `password login: no` |
| `users`, `sudoers` | a new shell user, a second uid 0, a NOPASSWD line nobody added | — |
| `cron` | a job that downloads and runs a script, runs from `/tmp`, or holds base64 | — |
| `startup` | anything in `ld.so.preload`, a new service, a changed sshd or pam file, `.bashrc` or `.ssh` | snap mount units, files changed by an update that day |
| `tmp-files` | programs or hidden files | — |
| `system-files` | a program under `/usr`, `/bin`, `/lib` with `5` (its checksum changed) | a missing file under `/etc` |
| `kernel` | a taint from a module nobody installed | a DKMS driver the user installed, like i915-sriov-dkms |
| `containers`, `container-procs` | an unknown image, privileged, `docker.sock` or host root mounted, a miner or a reverse shell (`bash -i`, `/dev/tcp`, `nc -e`) | containers set up that way on purpose, like Home Assistant on the host network |

When a row is unclear, look closer read-only: `cat /proc/<pid>/cmdline | tr '\0' ' '`, `ls -l /proc/<pid>/exe`, `docker inspect`. Never stop or change it.

## 4. What the internet can reach

From the Kuma host, which is outside the home:

```bash
for p in 21 22 80 81 139 443 445 3000 3306 3389 5000 5432 6379 8006 8080 8096 8123 8443 9000 9443; do
  nc -z -w 4 <home public ip> $p 2>/dev/null && echo "open $p"
done
```

The home public IP is `dig +short` of any app domain. From here, the same list against the Kuma host. Only 80, 443 and ports opened on purpose should answer.

## 5. Who got answers through the proxy

On the proxy machine, the current and the previous log of each app (`zcat -f proxy-host-N_access.log.1.gz; cat proxy-host-N_access.log`). Count, per app, the outside IPs that got a 2xx, leaving out the LAN, the Kuma host and the home IP. For an IP the user does not know, list what it asked for.

- sign: an unknown IP getting 2xx on API or admin paths
- normal: the front page or login page, and scanners asking for `/.env` or `/wp-login.php` and getting 4xx or 5xx

## 6. Known holes

From `nginx/proxy_host/*.conf` in the proxy's data folder (`server_name`, `$server`, `$port`), match each public app to its container and image tag. One WebSearch per app, "<app> <version> CVE". Keep only holes that need no login or a normal user's login and are fixed in a newer version. From the probe's `updates`: auto-updates off, security updates waiting, the running kernel against the newest one.

## 7. Write the report

`threat/<YYYY-MM-DD>-compromise-check.md`:

1. **Verdict** — Machine | Result: clean, look at this, or not checked and why
2. **What was checked** — the threat table below, with the result per row
3. **Looked odd, explained** — What | Why it is fine
4. **How someone could get in** — open ports, App | Running | Fixed in | Hole, updates waiting

Then show section 1 and every "look at this" row in chat, with the report's path.

## Threats this covers

| Threat | What it leaves | Sections |
|---|---|---|
| Cryptominers (Kinsing, XMRig) | CPU use, pool connections, `/tmp` programs | `top-cpu`, `miners`, `outbound-*`, `tmp-files` |
| SSH botnets (SSHStalker, Chalubo, Mirai forks) | new keys, logins, cron restarts | `ssh-keys`, `ssh-logins`, `cron` |
| Rootkits | `ld.so.preload`, hidden processes, fake kernel threads | `startup`, `hidden-pids`, `fake-kthreads` |
| Trojaned system programs | changed checksums | `system-files` |
| Bad container images | unknown image, privileged, `docker.sock` | `containers`, `container-procs` |
| Web app takeover | unknown IPs with 2xx on API paths | steps 5 and 6 |
| Kernel privilege escalation | an old kernel | `updates` |
