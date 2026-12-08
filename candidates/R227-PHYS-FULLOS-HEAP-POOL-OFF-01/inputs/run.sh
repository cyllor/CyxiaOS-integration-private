#!/usr/bin/env bash
set -euo pipefail
# Reviewed experiment input, never a production patch. Run in exact source checkout.
out=artifacts/r227-phys-heap-pool
mkdir -p "$out"
test "$(git rev-parse HEAD)" = "e6873b84ef82dc94a2bcba70446f7dce3aca1f3a"
test "$(git rev-parse HEAD^{tree})" = "f40e3b79145559356c70b7f0e96d6bdc937599e9"
git rev-parse HEAD HEAD^{tree} > "$out/source.txt"
export RUSTUP_TOOLCHAIN=1.95.0 PYTHONDONTWRITEBYTECODE=1 CYXIA_CONTROL_PLANE=off
rustc -vV > "$out/rustc.txt"
cargo -V > "$out/cargo.txt"
grep -q '^release: 1\.95\.0$' "$out/rustc.txt"
grep -q '^cargo 1\.95\.0 ' "$out/cargo.txt"
case "${1:?stage required}" in
  sysroot)
    # Use the producer's exact default x86 SDK location; no stale catalog.
    test ! -e artifacts/sysroot/x86_64-musl
    python3 -B tools/build_sysroot.py build --arch x86_64 --fetch --jobs 4 2>&1 | tee "$out/sysroot.log"
    test -s artifacts/sysroot/x86_64-musl/probe.elf
    cp artifacts/sysroot/x86_64-musl/build-report.json "$out/sysroot-report.json"
    ;;
  probe)
    python3 -B tools/build_sysroot.py probes --arch x86_64 --probe heap-pool-probe --jobs 4 2>&1 | tee "$out/probe.log"
    sdk=artifacts/sysroot/x86_64-musl
    test -s "$sdk/heap-pool-probe.elf"
    cp "$sdk/heap-pool-probe.elf" "$sdk/heap-pool-probe-layout.json" "$sdk/probes-build-report.json" "$out/"
    sha256sum "$sdk/probe.elf" "$sdk/heap-pool-probe.elf" "$sdk/sysroot/usr/lib/libc.a" "$sdk/bin/x86_64-linux-musl-cc" > "$out/sdk-inputs.sha256"
    ;;
  build)
    sha256sum -c "$out/sdk-inputs.sha256"
    cargo fetch --locked 2>&1 | tee "$out/cargo-fetch.log"
    python3 -B tools/os_x86.py build --graphics --ported --feature full-os --feature v0302-candidate --profile release --output "$out/build" 2>&1 | tee "$out/kernel-build.log"
    sha256sum "$out/build/kernel.elf" "$out/build/boot.bin" "$out/build/build-manifest.json" > "$out/build-inputs.sha256"
    ;;
  guest)
    sha256sum -c "$out/sdk-inputs.sha256"
    sha256sum -c "$out/build-inputs.sha256"
    qsrc="${RUNNER_TEMP:?}/qemu-source"
    test "$(git -C "$qsrc" rev-parse HEAD)" = f8ed81651e61d9c2166df6121ce2af0f44f06b3e
    sha256sum -c artifacts/v0302-registers/qemu-x86.sha256
    export PATH="$qsrc/build:$PATH" CYXIA_PINNED_QEMU_FIRMWARE="$qsrc/pc-bios"
    test "$(command -v qemu-system-x86_64)" = "$qsrc/build/qemu-system-x86_64"
    qemu-system-x86_64 --version > "$out/qemu-version.txt"
    grep -q 'version 10\.2\.2' "$out/qemu-version.txt"
    sha256sum "$qsrc/build/qemu-system-x86_64" "$qsrc/pc-bios/bios-256k.bin" > "$out/qemu-inputs.sha256"
    python3 -B tools/os_smoke.py --build "$out/build" --output "$out/guest" --scenario heap-pool 2>&1 | tee "$out/guest.log"
    ;;
  *) exit 2 ;;
esac
