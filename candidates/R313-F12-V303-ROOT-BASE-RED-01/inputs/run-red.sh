#!/usr/bin/env bash
# Coordinator-only diagnostic. Run from a disposable clean exact source checkout.
set -euo pipefail
input=$(cd -- "${F12_INPUT_DIR:?set to verified request inputs directory}" && pwd)
output=$(mkdir -p -- "${F12_OUTPUT_DIR:?set to external evidence directory}" && cd -- "$F12_OUTPUT_DIR" && pwd)
base=e4bf2086d6082636ba5f52cb5cf32a17830fc06a
tree=8ea8a702d861eb2551ff6707dc8b9b5b6d4a5978
p=crates/kernel-core/src/v0301_candidate/page_transfer.rs
[[ $(git rev-parse HEAD) == "$base" && $(git rev-parse 'HEAD^{tree}') == "$tree" ]]
[[ -z $(git status --porcelain --untracked-files=all) ]]
git rev-parse HEAD 'HEAD^{tree}' | tee "$output/source.txt"
while read -r hash path; do
  [[ $(git hash-object "$path") == "$hash" ]]
done <<'BLOBS'
e8e0b37b857409d3db89e4a6b68288ba8c105c8d crates/kernel-core/src/v0301_candidate/page_transfer.rs
2d5b8f095ec933055d9ae33380c8d8d668e5322d crates/kernel-core/src/v0301_candidate/quota.rs
48293dd225ecbe3fcd9aed6bb24035cc550bcbd6 crates/kernel-core/tests/v0301_page_transfer.rs
70214628d5701b3b6fd200cb68470550eebb0bc4 crates/kernel-core/src/v0301_candidate/versions.rs
0772d3347659c47eb6fbe668837babddee6957e8 crates/kernel-core/tests/v0301_candidate.rs
fd505481b79390eeb1e957e6d212a95f0d1683f2 crates/kernel-core/tests/v0301_atomic_admission.rs
b019ce9c6f1c4c849170551862adb7dcfa2f7028 crates/kernel-core/Cargo.toml
446b501726f62d157e4c790ec96c7c3908adb448 Cargo.lock
BLOBS
(cd "$input" && printf '%s\n' 'd6c6bbd07bfae8c1ab5b6ca5e15bb330a2ce4aca6f0a018763ccb7f29a80063c  fixture.patch' 'cde3b39c577005ec60f7a0b70185c97899c269c60f81a212cfec69872d0f737a  fixture.rs' | sha256sum -c -)
cp -- "$input/fixture.patch" "$input/fixture.rs" "$output/"
rustc +1.95.0 -Vv | tee "$output/rustc.txt"
cargo +1.95.0 -V | tee "$output/cargo.txt"
export CARGO_TARGET_DIR="$output/target"
git apply --check --index "$input/fixture.patch"
git apply --index "$input/fixture.patch"
cleanup() {
  local rc=$?
  trap - EXIT
  if ! git apply --reverse --index "$input/fixture.patch" || [[ -n $(git status --porcelain --untracked-files=all) ]] || [[ $(git rev-parse 'HEAD^{tree}') != "$tree" ]]; then
    echo 'cleanup failed; discard disposable checkout' >&2
    exit 125
  fi
  exit "$rc"
}
trap cleanup EXIT
[[ $(git diff --cached --name-only) == "$p" ]]
git diff --cached --check
git write-tree | tee "$output/test-tree.txt"
cmd=(cargo +1.95.0 test --locked --offline --target x86_64-unknown-linux-gnu -p cyxia-kernel-core --features v0301-candidate --lib r312_root_headroom)
printf '%q ' "${cmd[@]}" > "$output/command.txt"
printf '%s\n' '-- --nocapture --test-threads=1' >> "$output/command.txt"
set +e
"${cmd[@]}" -- --list > "$output/test-list.log" 2>&1
list_rc=$?
"${cmd[@]}" -- --nocapture --test-threads=1 > "$output/test.log" 2>&1
rc=$?
set -e
printf 'list_exit=%s\ntest_exit=%s\n' "$list_rc" "$rc" | tee "$output/exit.txt"
cat "$output/test-list.log" "$output/test.log"
git write-tree | tee "$output/test-tree-after.txt"
cmp "$output/test-tree.txt" "$output/test-tree-after.txt"
[[ $list_rc == 0 ]]
[[ $(grep -c 'r312_root_headroom_.*: test$' "$output/test-list.log") == 2 ]]
exit "$rc"
