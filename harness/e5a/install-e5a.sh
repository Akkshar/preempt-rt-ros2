#!/usr/bin/env bash
# E5a (paper/e5a-isolation-rule.md): create /opt/rtstudy/harness-e5a. Runs on the Pi as root;
# approved per use (CLAUDE.md hard rule 5).
#   sudo bash install-e5a.sh <staged params-e5a.env>
#
# The new folder is a copy of the deployed /opt/rtstudy/harness with two changes:
# - params.env is replaced by the E5a params file. Checked: the staged file differs from the
#   deployed params.env only in its "# E5a " header line and in LOOP_CPU ("" -> "3").
# - run.sh starts cyclictest under "taskset -c 0-3" (amendment 1, 2026-12-02). Under isolcpus,
#   cyclictest -S only starts threads on the CPUs in its default affinity (0-2); with the
#   affinity widened it starts one per CPU, CPU 3 included. Without isolation the prefix changes
#   nothing. Checked: run.sh differs from the deployed one in exactly that line.
# Every other file is byte-identical (sha256). Never overwrites: an existing target folder is a
# refusal.
set -euo pipefail

SRC="${1:?usage: install-e5a.sh <staged params-e5a.env>}"
BASE="${RTSTUDY_BASE:-/opt/rtstudy/harness}"          # overrides for the laptop test only
DST="${RTSTUDY_E5A_ROOT:-/opt/rtstudy}/harness-e5a"
CT='cyclictest -m -S '
TS='taskset -c 0-3 '

[[ -f "$BASE/params.env" ]] || { echo "missing $BASE/params.env" >&2; exit 1; }
[[ ! -e "$DST" ]] || { echo "$DST already exists; refusing to overwrite" >&2; exit 1; }
grep -q '^LOOP_CPU="3"' "$SRC" || { echo "$SRC does not set LOOP_CPU=\"3\"" >&2; exit 1; }
if ! diff <(grep -v '^# E5a ' "$SRC" | sed 's/^LOOP_CPU="3"/LOOP_CPU=""/') "$BASE/params.env" >/dev/null; then
  echo "$SRC differs from $BASE/params.env in more than the E5a header and LOOP_CPU" >&2; exit 1
fi
[[ "$(grep -c "^$CT" "$BASE/run.sh")" == 1 ]] || { echo "$BASE/run.sh: expected exactly one line starting '$CT'" >&2; exit 1; }

cp -a "$BASE" "$DST"
cp "$SRC" "$DST/params.env"
chmod --reference="$BASE/params.env" "$DST/params.env"
chown --reference="$BASE/params.env" "$DST/params.env"
sed -i "s/^$CT/$TS$CT/" "$DST/run.sh"
chmod --reference="$BASE/run.sh" "$DST/run.sh"
chown --reference="$BASE/run.sh" "$DST/run.sh"

a=$(cd "$BASE" && find . -type f ! -path ./params.env ! -path ./run.sh -exec sha256sum {} + | sort -k2 | sha256sum)
b=$(cd "$DST" && find . -type f ! -path ./params.env ! -path ./run.sh -exec sha256sum {} + | sort -k2 | sha256sum)
if [[ "$a" != "$b" ]]; then
  echo "copy check FAILED: $DST differs from $BASE outside params.env and run.sh; inspect by hand" >&2
  exit 1
fi
if [[ "$(grep -c "^$TS$CT" "$DST/run.sh")" != 1 ]] \
   || ! diff <(sed "s/^$TS$CT/$CT/" "$DST/run.sh") "$BASE/run.sh" >/dev/null; then
  echo "run.sh check FAILED: $DST/run.sh differs from $BASE/run.sh in more than the taskset prefix" >&2
  exit 1
fi
echo "created $DST (params.env replaced, run.sh with the taskset prefix, all other files byte-identical to $BASE)"
echo "params_sha256=$(sha256sum "$DST/params.env" | cut -d' ' -f1)"
echo "runsh_sha256=$(sha256sum "$DST/run.sh" | cut -d' ' -f1)"
echo "harness_sha256=$(cat "$DST"/*.sh "$DST/params.env" | sha256sum | cut -d' ' -f1)"
