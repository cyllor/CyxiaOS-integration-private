#!/usr/bin/env bash
set -euo pipefail
request_dir=$1
artifact_dir=$2
out=$3
mkdir -p "$out"
python3 -B "$request_dir/inputs/prepare.py" "$artifact_dir/github-actions-artifact-16388844928.zip" "$request_dir/inputs/lease_edges.rs" "$out/overlay"
rustc +1.95.0 -vV > "$out/rust.txt"
cargo +1.95.0 -V > "$out/cargo.txt"
result=0
run_case() {
  local name=$1 rc
  shift
  printf '%q ' timeout --kill-after=10s 480 "$@" > "$out/$name.command"
  printf '\n' >> "$out/$name.command"
  set +e
  timeout --kill-after=10s 480 "$@" > "$out/$name.log" 2>&1
  rc=$?
  set -e
  printf '%s\n' "$rc" > "$out/$name.exit"
  cat "$out/$name.log"
  if [ "$rc" -ne 0 ]; then result=1; fi
}
run_case lease cargo +1.95.0 test --locked --offline -p cyxia-kernel-core --features v0301-candidate,v0302-candidate --test d05_transition_effect -- lease_edges_ --nocapture --test-threads=1
run_case owner cargo +1.95.0 test --locked --offline -p cyxia-kernel-core --features v0301-candidate,v0302-candidate --lib control_plane::d05_owner_v0199:: -- --nocapture --test-threads=1
run_case adjacent cargo +1.95.0 test --locked --offline -p cyxia-kernel-core --features v0301-candidate,v0302-candidate --test domain_ipc_grants --test domain_ipc_receive_v3 --test socket_rights -- --nocapture --test-threads=1
exit "$result"
