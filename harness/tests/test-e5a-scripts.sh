#!/usr/bin/env bash
# Test of the E5a Pi-side scripts on temporary files (no Pi, no sudo, no real cmdline.txt):
# harness/e5a/set-isolation.sh and harness/e5a/install-e5a.sh.
#   bash harness/tests/test-e5a-scripts.sh
# SC2015: "X && ok || fail" is safe here, because ok only echoes and cannot fail.
# SC2181: the install's output is captured first and its exit code checked right after.
# shellcheck disable=SC2015,SC2181
set -uo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0
ok()   { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails+1)); }
BASE_LINE="console=tty1 root=/dev/nvme0n1p2 rootfstype=ext4 rootwait nvme_core.default_ps_max_latency_us=0 pcie_aspm=off pcie_port_pm=off fixrtc"
TOK="isolcpus=domain,managed_irq,3 irqaffinity=0-2"

# --- set-isolation.sh ---
printf '%s\n' "$BASE_LINE" > "$T/cmdline.txt"
RTSTUDY_CMDLINE_TXT="$T/cmdline.txt" bash "$H/e5a/set-isolation.sh" on >/dev/null 2>&1 && ok "on: exit 0" || fail "on: exit 0"
[[ "$(cat "$T/cmdline.txt")" == "$BASE_LINE $TOK" ]] && ok "on: tokens appended, rest unchanged" || fail "on: tokens appended, rest unchanged"
[[ "$(grep -c '' "$T/cmdline.txt")" == 1 ]] && ok "on: still one line" || fail "on: still one line"
RTSTUDY_CMDLINE_TXT="$T/cmdline.txt" bash "$H/e5a/set-isolation.sh" on >/dev/null 2>&1
[[ "$(grep -o 'isolcpus=' "$T/cmdline.txt" | wc -l)" == 1 ]] && ok "on twice: tokens not duplicated" || fail "on twice: tokens not duplicated"
RTSTUDY_CMDLINE_TXT="$T/cmdline.txt" bash "$H/e5a/set-isolation.sh" off >/dev/null 2>&1 && ok "off: exit 0" || fail "off: exit 0"
[[ "$(cat "$T/cmdline.txt")" == "$BASE_LINE" ]] && ok "off: back to the original line" || fail "off: back to the original line"
ls "$T"/cmdline.txt.bak-isolation-* >/dev/null 2>&1 && ok "backups written" || fail "backups written"
RTSTUDY_CMDLINE_TXT="$T/cmdline.txt" bash "$H/e5a/set-isolation.sh" maybe >/dev/null 2>&1 && fail "bad mode: refused" || ok "bad mode: refused"
printf 'a b\nc d\n' > "$T/two.txt"
RTSTUDY_CMDLINE_TXT="$T/two.txt" bash "$H/e5a/set-isolation.sh" on >/dev/null 2>&1 && fail "two lines: refused" || ok "two lines: refused"
printf '%s isolcpus=1\n' "$BASE_LINE" > "$T/other.txt"
RTSTUDY_CMDLINE_TXT="$T/other.txt" bash "$H/e5a/set-isolation.sh" off >/dev/null 2>&1
[[ "$(cat "$T/other.txt")" == "$BASE_LINE" ]] && ok "off removes any isolcpus token" || fail "off removes any isolcpus token"

# --- install-e5a.sh ---
mkdir -p "$T/opt/harness"
cp "$H/params.env" "$H/run.sh" "$H/watchdog.sh" "$T/opt/harness/"
out=$(RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E5A_ROOT="$T/opt" bash "$H/e5a/install-e5a.sh" "$H/params-e5a.env" 2>&1)
[[ $? == 0 ]] && ok "install: exit 0" || { fail "install: exit 0"; echo "$out"; }
cmp -s "$T/opt/harness-e5a/params.env" "$H/params-e5a.env" && ok "install: params.env is the E5a file" || fail "install: params.env is the E5a file"
cmp -s "$T/opt/harness-e5a/watchdog.sh" "$T/opt/harness/watchdog.sh" && ok "install: watchdog.sh identical" || fail "install: watchdog.sh identical"
[[ "$(diff "$T/opt/harness/run.sh" "$T/opt/harness-e5a/run.sh" | grep -c '^[<>]')" == 2 ]] \
  && ok "install: run.sh differs in exactly one line" || fail "install: run.sh differs in exactly one line"
grep -q '^taskset -c 0-3 cyclictest -m -S ' "$T/opt/harness-e5a/run.sh" \
  && ok "install: run.sh starts cyclictest under taskset -c 0-3" || fail "install: run.sh starts cyclictest under taskset -c 0-3"
echo "$out" | grep -q '^harness_sha256=' && ok "install: prints harness_sha256" || fail "install: prints harness_sha256"
RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E5A_ROOT="$T/opt" bash "$H/e5a/install-e5a.sh" "$H/params-e5a.env" >/dev/null 2>&1 \
  && fail "install again: refused (no overwrite)" || ok "install again: refused (no overwrite)"
rm -rf "$T/opt/harness-e5a"
sed 's/^RAMP_S=2 /RAMP_S=3 /' "$H/params-e5a.env" > "$T/bad.env"
RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E5A_ROOT="$T/opt" bash "$H/e5a/install-e5a.sh" "$T/bad.env" >/dev/null 2>&1 \
  && fail "install with another change: refused" || ok "install with another change: refused"
[[ ! -e "$T/opt/harness-e5a" ]] && ok "refused install leaves no folder" || fail "refused install leaves no folder"
mkdir -p "$T/opt2/harness"
cp "$H/params.env" "$H/watchdog.sh" "$T/opt2/harness/"
sed 's/^cyclictest -m -S /cyclictest -m /' "$H/run.sh" > "$T/opt2/harness/run.sh"
RTSTUDY_BASE="$T/opt2/harness" RTSTUDY_E5A_ROOT="$T/opt2" bash "$H/e5a/install-e5a.sh" "$H/params-e5a.env" >/dev/null 2>&1 \
  && fail "install with no 'cyclictest -m -S' line: refused" || ok "install with no 'cyclictest -m -S' line: refused"
[[ ! -e "$T/opt2/harness-e5a" ]] && ok "that refusal leaves no folder" || fail "that refusal leaves no folder"

echo "FAILURES: $fails"
exit $(( fails > 0 ))
