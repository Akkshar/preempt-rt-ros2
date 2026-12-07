#!/usr/bin/env bash
# Rebuild all three preemption models sequentially. Runs inside WSL.
# Stages the repo's build.sh first so the WSL copy can never drift from git.
set -euo pipefail
REPO=/mnt/c/Users/user/Claude/preempt-rt-ros2
cp "$REPO/kernel/build.sh" ~/rt-study/scripts/build.sh
chmod +x ~/rt-study/scripts/build.sh
sha256sum ~/rt-study/scripts/build.sh
for m in rt preempt voluntary; do
  echo "=== $m start $(date -Is)"
  ~/rt-study/scripts/build.sh "$m"
  echo "=== $m end $(date -Is)"
done
echo "=== ALL DONE $(date -Is)"
