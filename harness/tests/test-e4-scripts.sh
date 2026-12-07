#!/usr/bin/env bash
# Test of the E4 Pi-side scripts on temporary files (no Pi, no sudo, no real config.txt):
# harness/e4/set-temp-limit.sh and harness/e4/install-e4.sh.
#   bash harness/tests/test-e4-scripts.sh
set -uo pipefail
H="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0
ok()   { echo "ok   $1"; }
fail() { echo "FAIL $1"; fails=$((fails+1)); }

# --- set-temp-limit.sh ---
printf '[all]\nkernel=Image-6.12.105-rt-v2+\ntemp_limit=70\n#temp_limit=99\n' > "$T/config.txt"
RTSTUDY_CONFIG_TXT="$T/config.txt" bash "$H/e4/set-temp-limit.sh" 60 >/dev/null 2>&1 \
  && ok "set 60: exit 0" || fail "set 60: exit 0"
[[ "$(grep -c '^temp_limit=60$' "$T/config.txt")" == 1 ]] && ok "set 60: one temp_limit=60 line" || fail "set 60: one temp_limit=60 line"
grep -q '^#temp_limit=99$' "$T/config.txt" && ok "set 60: comment untouched" || fail "set 60: comment untouched"
grep -q '^kernel=Image-6.12.105-rt-v2+$' "$T/config.txt" && ok "set 60: kernel line untouched" || fail "set 60: kernel line untouched"
ls "$T"/config.txt.bak-temp_limit-* >/dev/null 2>&1 && ok "set 60: backup written" || fail "set 60: backup written"
grep -q '^temp_limit=70$' "$T"/config.txt.bak-temp_limit-* && ok "set 60: backup holds the old value" || fail "set 60: backup holds the old value"
RTSTUDY_CONFIG_TXT="$T/config.txt" bash "$H/e4/set-temp-limit.sh" 55 >/dev/null 2>&1 \
  && fail "set 55: refused" || ok "set 55: refused"
printf 'kernel=x\n' > "$T/none.txt"
RTSTUDY_CONFIG_TXT="$T/none.txt" bash "$H/e4/set-temp-limit.sh" 65 >/dev/null 2>&1 \
  && fail "no temp_limit line: refused" || ok "no temp_limit line: refused"
printf 'temp_limit=70\ntemp_limit=70\n' > "$T/two.txt"
RTSTUDY_CONFIG_TXT="$T/two.txt" bash "$H/e4/set-temp-limit.sh" 65 >/dev/null 2>&1 \
  && fail "two temp_limit lines: refused" || ok "two temp_limit lines: refused"

# --- install-e4.sh ---
mkdir -p "$T/opt/harness"
cp "$H/params.env" "$H/run.sh" "$H/watchdog.sh" "$T/opt/harness/"
out=$(RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E4_ROOT="$T/opt" bash "$H/e4/install-e4.sh" 60 "$H/params-e4-60.env" 2>&1)
[[ $? == 0 ]] && ok "install 60: exit 0" || { fail "install 60: exit 0"; echo "$out"; }
cmp -s "$T/opt/harness-e4-60/params.env" "$H/params-e4-60.env" && ok "install 60: params.env is the E4 file" || fail "install 60: params.env is the E4 file"
cmp -s "$T/opt/harness-e4-60/run.sh" "$T/opt/harness/run.sh" && ok "install 60: run.sh identical" || fail "install 60: run.sh identical"
cmp -s "$T/opt/harness/params.env" "$H/params.env" && ok "install 60: base params.env untouched" || fail "install 60: base params.env untouched"
echo "$out" | grep -q '^harness_sha256=' && ok "install 60: prints harness_sha256" || fail "install 60: prints harness_sha256"
RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E4_ROOT="$T/opt" bash "$H/e4/install-e4.sh" 60 "$H/params-e4-60.env" >/dev/null 2>&1 \
  && fail "install 60 again: refused (no overwrite)" || ok "install 60 again: refused (no overwrite)"
RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E4_ROOT="$T/opt" bash "$H/e4/install-e4.sh" 65 "$H/params-e4-60.env" >/dev/null 2>&1 \
  && fail "install 65 with the 60 file: refused" || ok "install 65 with the 60 file: refused"
sed 's/^RAMP_S=2 /RAMP_S=3 /' "$H/params-e4-65.env" > "$T/bad-65.env"
RTSTUDY_BASE="$T/opt/harness" RTSTUDY_E4_ROOT="$T/opt" bash "$H/e4/install-e4.sh" 65 "$T/bad-65.env" >/dev/null 2>&1 \
  && fail "install 65 with another change: refused" || ok "install 65 with another change: refused"
[[ ! -e "$T/opt/harness-e4-65" ]] && ok "refused installs leave no folder" || fail "refused installs leave no folder"

echo "FAILURES: $fails"
exit $(( fails > 0 ))
