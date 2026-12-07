#!/usr/bin/env bash
# E4 (paper/e4-throttling-rule.md): create the harness folder for one limit. Runs on the Pi as
# root; needs approval per use (CLAUDE.md hard rule 5).
#   sudo bash install-e4.sh <65|60> <staged params-e4-<limit>.env>
#
# /opt/rtstudy/harness-e4-<limit>/ becomes a copy of the deployed /opt/rtstudy/harness with only
# params.env replaced by the E4 params file. The script checks that:
#   - the staged file differs from the deployed params.env only in its "# E4 " header line and in
#     TEMP_LIMIT_C (70 -> <limit>);
#   - every other file in the new folder is byte-identical to the deployed harness (sha256).
# It never overwrites: an existing target folder is a refusal. /opt/rtstudy/harness is not touched.
set -euo pipefail

LIM="${1:?usage: install-e4.sh 65|60 <staged params file>}"
SRC="${2:?usage: install-e4.sh 65|60 <staged params file>}"
case "$LIM" in
  65|60) ;;
  *) echo "not an E4 candidate limit: $LIM (allowed: 65 60)" >&2; exit 1 ;;
esac
BASE="${RTSTUDY_BASE:-/opt/rtstudy/harness}"          # overrides for the laptop test only
DST="${RTSTUDY_E4_ROOT:-/opt/rtstudy}/harness-e4-$LIM"

[[ -f "$BASE/params.env" ]] || { echo "missing $BASE/params.env" >&2; exit 1; }
[[ ! -e "$DST" ]] || { echo "$DST already exists; refusing to overwrite" >&2; exit 1; }
grep -qx "TEMP_LIMIT_C=$LIM" "$SRC" || { echo "$SRC does not set TEMP_LIMIT_C=$LIM" >&2; exit 1; }
if ! diff <(grep -v '^# E4 ' "$SRC" | sed "s/^TEMP_LIMIT_C=$LIM\$/TEMP_LIMIT_C=70/") "$BASE/params.env" >/dev/null; then
  echo "$SRC differs from $BASE/params.env in more than the E4 header and TEMP_LIMIT_C" >&2; exit 1
fi

cp -a "$BASE" "$DST"
cp "$SRC" "$DST/params.env"
chmod --reference="$BASE/params.env" "$DST/params.env"
chown --reference="$BASE/params.env" "$DST/params.env"

a=$(cd "$BASE" && find . -type f ! -path ./params.env -exec sha256sum {} + | sort -k2 | sha256sum)
b=$(cd "$DST" && find . -type f ! -path ./params.env -exec sha256sum {} + | sort -k2 | sha256sum)
if [[ "$a" != "$b" ]]; then
  echo "copy check FAILED: $DST differs from $BASE outside params.env; removing nothing, inspect by hand" >&2
  exit 1
fi
echo "created $DST (all files except params.env byte-identical to $BASE)"
echo "params_sha256=$(sha256sum "$DST/params.env" | cut -d' ' -f1)"
echo "harness_sha256=$(cat "$DST"/*.sh "$DST/params.env" | sha256sum | cut -d' ' -f1)"
