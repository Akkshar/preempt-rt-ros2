#!/usr/bin/env bash
# E4 (paper/e4-throttling-rule.md): set the firmware thermal limit in config.txt. Runs on the Pi as
# root; needs approval per use (CLAUDE.md hard rule 5). Deployed as /opt/rtstudy/set-temp-limit.sh,
# outside every harness folder, so no folder's harness_sha256 changes.
#   sudo /opt/rtstudy/set-temp-limit.sh 70|65|60
#
# Replaces the one existing temp_limit= line, after a timestamped backup next to config.txt (as
# switch-kernel.sh does). Refuses if there is not exactly one such line: the campaign set
# temp_limit=70 on 2026-10-21, so the line must exist. The value takes effect at the next boot;
# this script does not reboot. After the reboot, check with `vcgencmd get_config temp_limit`
# (run.sh also marks a run INVALID if the firmware's limit differs from the params file's).
set -euo pipefail

LIM="${1:?usage: set-temp-limit.sh 70|65|60}"
case "$LIM" in
  70|65|60) ;;
  *) echo "not an E4 limit: $LIM (allowed: 70 65 60)" >&2; exit 1 ;;
esac

CFG="${RTSTUDY_CONFIG_TXT:-/boot/firmware/config.txt}"   # override for the laptop test only
n=$(grep -c '^temp_limit=' "$CFG" || true)
[[ "$n" == 1 ]] || { echo "expected exactly one temp_limit= line in $CFG, found $n" >&2; exit 1; }

cp -p "$CFG" "$CFG.bak-temp_limit-$(date +%Y%m%dT%H%M%S)"
sed -i "s|^temp_limit=.*|temp_limit=$LIM|" "$CFG"
grep -n '^temp_limit=' "$CFG"
sync
echo "temp_limit=$LIM written to $CFG; it takes effect at the next boot"
