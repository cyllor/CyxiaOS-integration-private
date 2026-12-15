#!/usr/bin/env bash
set -euo pipefail
out="$RUNNER_TEMP/r398-evidence"
root="$GITHUB_WORKSPACE/validation/r398-qemu-decoder-repro"
public="$GITHUB_WORKSPACE/public-source/tools/qemu"
pristine="$RUNNER_TEMP/r398-pristine"
src="$RUNNER_TEMP/r398-clean-source"
mkdir -p "$out"
printf '%s\n' \
  "b92d2ce14bca13cae43338729de3226c1ad9f469dc9947e1bd5c465d753876fd  $public/cyxia-per-vcpu-pmu.patch" \
  "9c9afb3949157b11298c0ee5af35adefda588f026f5d38cd5a91ecdf4b5070aa  $public/cyxia-mttcg-cntpct.patch" \
  "913d64a3ec851b8d190a55ec7cad0a578fc45c187fa03441a9ec35804b54b0ec  $root/decoder.patch" | sha256sum -c | tee "$out/patches.log"
git clone --depth=1 --single-branch --branch v10.2.2 https://github.com/qemu/qemu.git "$pristine"
test "$(git -C "$pristine" rev-parse HEAD)" = f8ed81651e61d9c2166df6121ce2af0f44f06b3e
test "$(git -C "$pristine" rev-parse 'HEAD^{tree}')" = 06b011bd349016ff5e04696af1e11dcd8dc093a2
git -C "$pristine" rev-parse HEAD 'HEAD^{tree}' > "$out/upstream.txt"
for seed in 1 42; do
  dest="$out/seed-$seed"
  mkdir -p "$dest"
  date -u +%FT%TZ > "$dest/started.txt"
  test ! -e "$src"
  cp -a "$pristine" "$src"
  test -z "$(git -C "$src" status --porcelain)"
  printf '%s\n' "91e068b1993166ba9bf259573f457342c54de70a117f7db42355a3a50fcc0c68  $src/scripts/decodetree.py" | sha256sum -c
  for patch in "$public/cyxia-per-vcpu-pmu.patch" "$public/cyxia-mttcg-cntpct.patch" "$root/decoder.patch"; do
    git -C "$src" apply --check "$patch"
    git -C "$src" apply "$patch"
  done
  git -C "$src" diff --check
  printf '%s\n' "2da62c719f540ccc44542e059f9737ad1aed0eee9396904059c6d6eecbdb62f7  $src/scripts/decodetree.py" | sha256sum -c
  git -C "$src" diff --binary > "$dest/applied.patch"
  printf '%s\n' "$seed" > "$dest/python-hash-seed.txt"
  (
    cd "$src"
    export PYTHONHASHSEED="$seed"
    ./configure --target-list=aarch64-softmmu --disable-docs --disable-gtk --disable-sdl --disable-opengl --disable-werror 2>&1 | tee "$dest/configure.log"
    ninja -C build qemu-system-aarch64 2>&1 | tee "$dest/build.log"
  )
  install -m 0755 "$src/build/qemu-system-aarch64" "$dest/qemu-system-aarch64"
  "$dest/qemu-system-aarch64" --version | tee "$dest/version.txt"
  grep -F '10.2.2' "$dest/version.txt"
  objcopy --dump-section .text="$dest/qemu.text.bin" "$dest/qemu-system-aarch64" "$dest/qemu-copy-for-objcopy"
  rm -- "$dest/qemu-copy-for-objcopy"
  python3 -B "$root/compare.py" --collect "$src/build" "$dest"
  date -u +%FT%TZ > "$dest/completed.txt"
  test "$src" = "$RUNNER_TEMP/r398-clean-source"
  rm -rf -- "$src"
done
