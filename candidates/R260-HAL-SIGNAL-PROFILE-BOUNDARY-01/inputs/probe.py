#!/usr/bin/env python3
"""Read-only host characterization; no product patch, no QEMU, no formal verdict."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path.cwd()
HEAD = "70184f3824e7130fca632f3a38eb2eab2a24e643"
TREE = "ab947bf29a013f0c42e5daa6f06a9960418cc0c7"
BLOBS = {
    "crates/posix/src/signal.rs": "486aefd5a88871acaae82a68b08f015609bb8077",
    "crates/posix/src/signal/vdso_trampoline.rs": "55a6c608b1ba68b5e7faee2cd4a5af4c7d371e9e",
    "crates/posix/tests/signal_unwind.rs": "442245dca0480496bc0709d0c679960f59f74297",
    "crates/arch-aarch64/src/entry.S": "240743482d123cfd574c5d4cba0fbea20bab4750",
    "kernel/src/desktop/user/signals.rs": "7ce6b1bdea0b5891c94c06f8975d355e76122f8e",
}
RUST = r"""
use cyxia_posix::signal::{FRAME_BYTES, FrameState, Info, encode_frame, decode_frame};
use cyxia_posix::signal::vdso_trampoline::{
    HandlerState, SigreturnVdso, TRAMPOLINE_BYTES, PAGE_BYTES,
    PROT_READ, PROT_EXEC, MAX_SIGNAL_DEPTH
};

const LIMIT: u64 = 1 << 39;
const OUTER: u64 = 0x03007000;
const INNER: u64 = 0x03005000;
fn image(base: u64, len: u64) -> bool {
    SigreturnVdso::new(base, len, PROT_READ | PROT_EXEC, 0, &TRAMPOLINE_BYTES).is_ok()
}
fn frame(pc: u64, sp: u64) -> [u8; FRAME_BYTES] {
    let state = FrameState { pc, sp, ..FrameState::EMPTY };
    let mut bytes = [0; FRAME_BYTES];
    encode_frame(&mut bytes, &state, 0, 10, Info::EMPTY).unwrap();
    bytes
}
#[test]
fn characterize_reference_va_boundary() {
    assert!(image(LIMIT-PAGE_BYTES, PAGE_BYTES));
    assert!(image(LIMIT, PAGE_BYTES));
    assert!(image(LIMIT-PAGE_BYTES, 2*PAGE_BYTES));
    assert!(!image(1<<48, PAGE_BYTES));
    let end = LIMIT - FRAME_BYTES as u64;
    assert!(HandlerState::new(0x05001000).enter(end).is_ok());
    assert!(HandlerState::new(0x05001000).enter(end+16).is_ok());
    assert!(HandlerState::new(0x05001000).enter(LIMIT).is_ok());
    assert!(decode_frame(&frame(LIMIT-4, LIMIT-16)).is_ok());
    assert!(decode_frame(&frame(LIMIT, 0x03008000)).is_ok());
    assert!(decode_frame(&frame(0x01003000, LIMIT)).is_ok());
    println!("HOST_OBSERVATION 39-bit boundary mismatch in pure numeric predicates; not proof of actual admitted mappings");
}
#[test]
fn characterize_nonlocal_exit_custody_gap() {
    let bytes = frame(0x01003000, 0x03008000);
    let mut baseline = HandlerState::new(0x05001000);
    baseline.enter(OUTER).unwrap();
    assert!(baseline.sigreturn(&bytes, OUTER).is_ok());
    let mut h = HandlerState::new(0x05001000);
    h.enter(OUTER).unwrap();
    h.enter(INNER).unwrap();
    // Model the inner handler leaving via siglongjmp without rt_sigreturn.
    // No production integration or real libc invocation here.
    assert!(h.sigreturn(&bytes, OUTER).is_err());
    assert_eq!(h.depth(), 2);
    let mut repeated = HandlerState::new(0x05001000);
    for _ in 0..MAX_SIGNAL_DEPTH {
        repeated.enter(OUTER).unwrap();
    }
    assert!(repeated.enter(OUTER).is_err());
    println!("HOST_OBSERVATION private frame chain persists without explicit nonlocal-exit reconciliation");
}
"""
def run(args, cwd=ROOT, **kwargs):
    print("COMMAND", repr(args), flush=True)
    return subprocess.run(args, cwd=cwd, check=True, **kwargs)

def output(args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()

assert output(["git", "rev-parse", "HEAD"]) == HEAD
assert output(["git", "rev-parse", "HEAD^{tree}"]) == TREE
for path, expected in BLOBS.items():
    assert output(["git", "hash-object", path]) == expected, path
env = dict(os.environ, RUSTUP_TOOLCHAIN="1.95.0")
run(["rustc", "-Vv"], env=env)
run(["cargo", "-V"], env=env)
with tempfile.TemporaryDirectory(prefix="r260-hal-profile-") as tmp:
    tmp = Path(tmp)
    src = tmp / "source"
    src.mkdir()
    archive = tmp / "source.tar"
    run(["git", "archive", "--format=tar", "-o", str(archive), HEAD])
    run(["tar", "-xf", str(archive), "-C", str(src)])
    dest = src / "crates/posix/tests/r260_hal_profile_probe.rs"
    assert not dest.exists()
    dest.write_text(RUST, encoding="utf-8")
    env["CARGO_TARGET_DIR"] = str(tmp / "target")
    common = ["cargo", "test", "--locked", "--offline", "-p", "cyxia-posix"]
    run(common + ["--test", "r260_hal_profile_probe", "--", "--nocapture", "--test-threads=1"], cwd=src, env=env)
    run(common + ["--test", "signal_unwind", "--", "--nocapture", "--test-threads=1"], cwd=src, env=env)
print("HOST_CHARACTERIZATION_ONLY; formal and native execution remain NOT_RUN", flush=True)
