#!/usr/bin/env bash
# Build all three x86 preemption models sequentially. Runs inside WSL.
# Stages the repo's build-x86.sh first so the WSL copy can never drift from git.
set -euo pipefail
REPO=/mnt/c/Users/user/Claude/preempt-rt-ros2
cp "$REPO/kernel/build-x86.sh" ~/rt-study/scripts/build-x86.sh
chmod +x ~/rt-study/scripts/build-x86.sh
sha256sum ~/rt-study/scripts/build-x86.sh
# Optional args restrict the models (default: all three), e.g. "preempt voluntary".
MODELS=("$@"); (( ${#MODELS[@]} )) || MODELS=(rt preempt voluntary)
for m in "${MODELS[@]}"; do
  echo "=== $m start $(date -Is)"
  ~/rt-study/scripts/build-x86.sh "$m"
  echo "=== $m end $(date -Is)"
done
echo "=== ALL DONE $(date -Is)"
