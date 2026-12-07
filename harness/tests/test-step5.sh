#!/usr/bin/env bash
# Tests run.sh step 5 (READY/go) with the real code extracted from run.sh and the real go
# snippet from campaign.go_command (GO_LEAD_S patched to 3 s). Timings shortened. Run in WSL/Linux:
#   bash harness/tests/test-step5.sh
set -uo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"

T=$(mktemp -d)
mkdir -p "$T/runs"
python3 -c "import sys; sys.path.insert(0, \"$REPO/harness\"); import campaign; campaign.PI_RUNS = \"@RUNS@\"; campaign.GO_LEAD_S = 3; print(campaign.go_command(\"@ID@\"))" > "$T/go-template.sh"
awk '/^# --- 5\./{p=1} /^echo "\$FAN_STATE" > "\$FAN\/cur_state"/{p=0} p' "$REPO/harness/run.sh" > "$T/step5.sh"
echo "extracted $(wc -l < "$T/step5.sh") lines of step 5"
fail=0
check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1 ($2)"; fail=1; fi; }
gocmd() { sed -e "s|@ID@|$1|g" -e "s|@RUNS@|$T/runs|g" "$T/go-template.sh"; }
start_pi() {  # id grace go_timeout
  local id=$1
  mkdir -p "$T/runs/$id"
  cat > "$T/pi-$id.sh" <<EOP
set -euo pipefail
OUT=$T/runs/$id; GRACE_S=$2; GO_TIMEOUT_S=$3; GO_FILE=/tmp/rtstudy-$id.go; STATUS=""
rm -f "\$GO_FILE"
log() { echo "\$(date -Is) \$*"; }
trap 'echo "\$STATUS" > \$OUT/STATUS.test; rm -f "\$GO_FILE"' EXIT
. $T/step5.sh
echo "phase1_actual_wall_ns=\$(date +%s%N)" >> \$OUT/manifest.env
EOP
  bash "$T/pi-$id.sh" > "$T/runs/$id/log" 2>&1 &
  PIPID=$!
}
val() { sed -n "s/^$2=//p" "$T/runs/$1/manifest.env"; }

echo "A normal: go 2 s after READY, grace 8 s -> start exactly ready+8"
start_pi A 8 60; sleep 2; outA=$(bash -c "$(gocmd A)"); outA2=$(bash -c "$(gocmd A)"); wait $PIPID
echo "  go answer: $outA"
r=$(val A ready_wall_ns); p=$(val A phase1_planned_wall_ns); a=$(val A phase1_actual_wall_ns)
check "planned = ready + 8 s" "[ $((p - r)) -eq 8000000000 ]"
check "answer carries planned" "[ \"\$(echo $outA | cut -d' ' -f2)\" = $p ]"
check "repeat returns same planned (idempotent)" "[ \"\$(echo $outA2 | cut -d' ' -f2)\" = $p ]"
check "actual start within 50 ms after planned" "[ $((a - p)) -ge 0 ] && [ $((a - p)) -lt 50000000 ]"
check "grace_actual_s = 8" "[ $(val A grace_actual_s) = 8 ]"
check "status empty (continues to phase 1)" "[ -z \"\$(cat $T/runs/A/STATUS.test)\" ]"
check "go file removed" "[ ! -e /tmp/rtstudy-A.go ]"

echo "B late go: grace 4 s, go 6 s after READY -> start = go + 3 s lead"
start_pi B 4 60; sleep 6; outB=$(bash -c "$(gocmd B)"); wait $PIPID
r=$(val B ready_wall_ns); p=$(val B phase1_planned_wall_ns); s=$(val B go_seen_wall_ns); a=$(val B phase1_actual_wall_ns)
n=$(echo "$outB" | cut -d' ' -f3)
check "planned > ready + grace" "[ $((p - r)) -gt 4000000000 ]"
check "planned - Pi now in answer is 3 s lead (+-0.2 s)" "[ $((p - n)) -gt 2800000000 ] && [ $((p - n)) -le 3000000000 ]"
check "run.sh saw go within ~1.1 s" "[ $((s - (p - 3000000000))) -lt 1100000000 ]"
check "actual start within 50 ms after planned" "[ $((a - p)) -ge 0 ] && [ $((a - p)) -lt 50000000 ]"
check "grace_actual_s recorded (9)" "[ $(val B grace_actual_s) -ge 8 ]"

echo "D no go: timeout 5 s -> INVALID, no phase 1"
start_pi D 3 5; t0=$(date +%s); wait $PIPID; t1=$(date +%s)
check "INVALID no go" "grep -q 'INVALID no go from the laptop within 5s' $T/runs/D/STATUS.test"
check "waited ~5 s" "[ $((t1 - t0)) -ge 5 ] && [ $((t1 - t0)) -le 7 ]"
check "no phase1_actual" "[ -z \"\$(val D phase1_actual_wall_ns)\" ]"

echo "E too late: timeout 20 s, go at 6 s (inside the last 15 s) -> TOOLATE, no file"
start_pi E 3 20; sleep 6; outE=$(bash -c "$(gocmd E)")
check "answer TOOLATE" "[ \"$outE\" = TOOLATE ]"
check "no go file written" "[ ! -e /tmp/rtstudy-E.go ]"
wait $PIPID
check "run ends INVALID no go" "grep -q 'INVALID no go' $T/runs/E/STATUS.test"

echo "F bad go file content -> INVALID"
start_pi F 3 30; sleep 1; echo abc > /tmp/rtstudy-F.go; wait $PIPID
check "INVALID bad go file" "grep -q 'INVALID bad go file' $T/runs/F/STATUS.test"
echo "F2 go file earlier than ready+grace -> INVALID"
start_pi F2 10 30; sleep 1; echo $(( $(date +%s%N) + 2000000000 )) > /tmp/rtstudy-F2.go; wait $PIPID
check "INVALID bad go file (too early)" "grep -q 'INVALID bad go file' $T/runs/F2/STATUS.test"

echo "G run already ended -> ENDED; H no READY -> NOREADY"
mkdir -p "$T/runs/G" "$T/runs/H"; echo "ready_wall_ns=1" > "$T/runs/G/manifest.env"; echo VALID > "$T/runs/G/STATUS"
echo "start_wall=x" > "$T/runs/H/manifest.env"
check "ENDED" "[ \"\$(bash -c \"\$(gocmd G)\")\" = ENDED ]"
check "NOREADY" "[ \"\$(bash -c \"\$(gocmd H)\")\" = NOREADY ]"
check "no go files for G/H" "[ ! -e /tmp/rtstudy-G.go ] && [ ! -e /tmp/rtstudy-H.go ]"

rm -rf "$T"
if [ $fail = 0 ]; then echo "ALL STEP-5 TESTS PASSED"; else echo "SOME TESTS FAILED"; exit 1; fi
