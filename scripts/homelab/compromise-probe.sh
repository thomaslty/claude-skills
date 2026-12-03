#!/usr/bin/env bash
# Read-only compromise probe for one Linux machine. Run it over SSH:
#   ssh -o BatchMode=yes <user>@<host> 'bash -s' < ~/.claude/scripts/homelab/compromise-probe.sh
# It only reads: no file, setting, package, container or process is changed.
# Root-only checks use sudo -n, so they are skipped (empty) when sudo asks for a password.

SUDO=""
sudo -n true 2>/dev/null && SUDO="sudo -n"
DOCKER="docker"
docker ps -q 2>/dev/null 1>/dev/null || DOCKER="$SUDO docker"
PRIV='(10\.|127\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|169\.254\.|\[::1\]|\[fe80|\[::ffff:(10|127|192\.168)\.)'
section() { printf '\n### %s\n' "$1"; }
ports_listening() { "$@" ss -tlnH 2>/dev/null | awk '{n=split($4,a,":"); print a[n]}' | sort -u | tr '\n' ' '; }

section host
echo "name: $(hostname)"
echo "time: $(date -u '+%F %T') UTC"
echo "up: $(uptime -p 2>/dev/null)"
echo "kernel: $(uname -r)"
. /etc/os-release 2>/dev/null && echo "os: $PRETTY_NAME"
echo "sudo: $([ -n "$SUDO" ] && echo yes || echo no)"

section top-cpu
ps -eo pid,user,%cpu,%mem,etime,comm --sort=-%cpu | head -11

section miners
ps -eo pid,user,%cpu,args | grep -iE 'xmrig|minerd|cpuminer|kdevtmpfsi|kinsing|c3pool|nanopool|supportxmr|stratum\+|/tmp/|/var/tmp/|/dev/shm/' | grep -v grep | cut -c1-220

section odd-exe
for p in /proc/[0-9]*; do
  exe=$($SUDO readlink "$p/exe" 2>/dev/null) || continue
  case "$exe" in
    *'(deleted)') ;;
    /usr/*|/bin/*|/sbin/*|/lib/*|/lib64/*|/opt/*|/snap/*) continue ;;
  esac
  where=host
  grep -qE 'docker|containerd|kubepods|libpod' "$p/cgroup" 2>/dev/null && where=container
  echo "$where ${p#/proc/} $(cat "$p/comm" 2>/dev/null) $exe"
done | sort -k1,1 -k4 -u | head -50

section hidden-pids
for pid in $(comm -23 <(ls /proc | grep -E '^[0-9]+$' | sort) <(ps -e -o pid= | tr -d ' ' | sort)); do
  [ -d "/proc/$pid" ] && ! ps -p "$pid" 1>/dev/null 2>/dev/null && echo "$pid $(cat "/proc/$pid/comm" 2>/dev/null)"
done

section fake-kthreads
for p in /proc/[0-9]*; do
  c=$(cat "$p/comm" 2>/dev/null)
  case "$c" in
    kworker*|ksoftirqd*|kthreadd|migration*|rcu_*|watchdog*|kswapd*|jbd2*)
      e=$($SUDO readlink "$p/exe" 2>/dev/null) && [ -n "$e" ] && echo "${p#/proc/} $c $e" ;;
  esac
done

section outbound-host
L=" $(ports_listening $SUDO) "
$SUDO ss -tnpH state established 2>/dev/null |
  awk -v L="$L" '{n=split($3,a,":"); if (!index(L, " " a[n] " ")) print $4, $5}' |
  grep -vE "^$PRIV" | sed -E 's/:(3333|4444|5555|7777|14444|45700) /:\1 <-- mining-pool port /' | sort | uniq -c | sort -rn | head -30

section outbound-containers
for c in $($DOCKER ps -q 2>/dev/null); do
  pid=$($DOCKER inspect -f '{{.State.Pid}}' "$c")
  name=$($DOCKER inspect -f '{{.Name}}' "$c" | tr -d /)
  L=" $(ports_listening $SUDO nsenter -t "$pid" -n) "
  $SUDO nsenter -t "$pid" -n ss -tnH state established 2>/dev/null |
    awk -v L="$L" -v n="$name" '{k=split($3,a,":"); if (!index(L, " " a[k] " ")) print n, $4}'
done | grep -vE " $PRIV" | sed -E 's/:(3333|4444|5555|7777|14444|45700)$/:\1 <-- mining-pool port/' | sort | uniq -c | sort -rn | head -30

section listening
$SUDO ss -tulpnH 2>/dev/null | awk '{print $1, $5, $7}' | sort -u

section ssh-keys
for f in /root/.ssh/authorized_keys /home/*/.ssh/authorized_keys; do
  $SUDO test -f "$f" || continue
  echo "== $f"
  $SUDO sed -E 's/(AAAA[A-Za-z0-9+\/]{8})[A-Za-z0-9+\/=]*/\1.../' "$f" | grep -vE '^\s*(#|$)'
done

section ssh-logins
LOG=$($SUDO journalctl --since '-30 days' --no-pager -q 2>/dev/null | grep -a 'sshd')
[ -n "$LOG" ] || LOG=$($SUDO zcat -f /var/log/auth.log* 2>/dev/null | grep -a 'sshd')
printf '%s\n' "$LOG" | grep -aE 'Accepted (publickey|password|keyboard-interactive|hostbased|gssapi)' | sed -E 's/.*Accepted ([a-z-]+) for ([^ ]+) from ([^ ]+).*/\2 from \3 by \1/' | sort | uniq -c | sort -rn
echo "failed attempts: $(printf '%s\n' "$LOG" | grep -acE 'Failed password|Invalid user|maximum authentication')"
echo "password login: $($SUDO sshd -T 2>/dev/null | awk '$1 == "passwordauthentication" {print $2}')"

section users
awk -F: '$7 !~ /(nologin|false|sync|halt|shutdown)$/ {print $1, $3, $6, $7}' /etc/passwd
echo "uid 0: $(awk -F: '$3 == 0 {print $1}' /etc/passwd | tr '\n' ' ')"

section sudoers
$SUDO grep -rhvE '^\s*(#|$|Defaults)' /etc/sudoers /etc/sudoers.d/ 2>/dev/null

section cron
for u in $(cut -d: -f1 /etc/passwd); do
  jobs=$($SUDO crontab -l -u "$u" 2>/dev/null | grep -vE '^\s*(#|$)')
  [ -n "$jobs" ] && printf '== crontab %s\n%s\n' "$u" "$jobs"
done
ls -la --time-style=+%F /etc/cron.d 2>/dev/null | sed 1d

section startup
if [ -s /etc/ld.so.preload ]; then echo "ld.so.preload:"; cat /etc/ld.so.preload; else echo "ld.so.preload: none"; fi
echo "changed in the last 21 days:"
$SUDO find /etc/systemd/system /usr/lib/systemd/system /etc/init.d /etc/rc.local /etc/profile.d /etc/cron.d /etc/cron.hourly /etc/cron.daily /var/spool/cron /etc/ssh /etc/pam.d /etc/ld.so.conf.d /etc/update-motd.d /root/.bashrc /root/.profile /root/.ssh /home/*/.bashrc /home/*/.profile /home/*/.ssh /home/*/.config/systemd -newermt '-21 days' -type f 2>/dev/null | head -40

section tmp-files
$SUDO find /tmp /var/tmp /dev/shm -xdev \( -type f -perm -u+x -o -name '.*' \) 2>/dev/null | grep -vE '\.(X11|ICE|font|XIM|Test)-unix' | head -20

section system-files
command -v dpkg 1>/dev/null && $SUDO dpkg --verify 2>/dev/null | grep -v ' c /' | head -30

section kernel
t=$(cat /proc/sys/kernel/tainted)
echo "tainted: $t"
[ "$t" != 0 ] && $SUDO dmesg 2>/dev/null | grep -iE 'taint|module verification' | head -5

section containers
$DOCKER ps --format '{{.Names}} | {{.Image}} | {{.Status}}' 2>/dev/null
echo "risky settings:"
for c in $($DOCKER ps -q 2>/dev/null); do
  $DOCKER inspect --format '{{.Name}} privileged={{.HostConfig.Privileged}} net={{.HostConfig.NetworkMode}} pid={{.HostConfig.PidMode}}{{range .Mounts}}{{if eq .Source "/var/run/docker.sock"}} docker.sock{{end}}{{if eq .Source "/"}} host-root{{end}}{{end}}' "$c"
done | grep -E 'privileged=true|net=host|pid=host|docker.sock|host-root'
echo "busiest:"
$DOCKER stats --no-stream --format '{{.CPUPerc}} {{.Name}}' 2>/dev/null | sort -rn | head -5

section container-procs
for c in $($DOCKER ps --format '{{.Names}}' 2>/dev/null); do
  $DOCKER top "$c" -eo pid,user,pcpu,args 2>/dev/null | sed 1d | sed "s|^|$c: |"
done | grep -iE 'xmrig|miner|stratum|kinsing|kdevtmpfsi|/dev/shm/|/tmp/|curl .*\| *(ba)?sh|wget .*\| *(ba)?sh|bash -i|/dev/tcp|nc -e' | cut -c1-220 | head -20

section updates
grep -hE 'Update-Package-Lists|Unattended-Upgrade' /etc/apt/apt.conf.d/20auto-upgrades 2>/dev/null
echo "lists refreshed: $(stat -c %y /var/lib/apt/periodic/update-success-stamp 2>/dev/null | cut -d. -f1)"
UP=$(apt list --upgradable 2>/dev/null | grep -v '^Listing')
echo "waiting: $(printf '%s\n' "$UP" | grep -c .) updates, $(printf '%s\n' "$UP" | grep -c -- '-security') of them security"
echo "kernel running: $(uname -r)"
printf '%s\n' "$UP" | grep -E '^linux-image-generic/' | sed -E 's/ \[.*//'
[ -f /var/run/reboot-required ] && echo "reboot required"
true
