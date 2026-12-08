#!/usr/bin/env python3
"""Run only in an isolated, coordinator-reviewed exact source checkout."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

HEAD = "f5be6f1036f5e84fec1766994f09cae052dec847"
TREE = "eef0f5348c58661125833406f286b457bdbf5b7e"
root = Path.cwd()

def git(*args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

assert git("rev-parse", "HEAD") == HEAD
assert git("rev-parse", "HEAD^{tree}") == TREE
assert not git("status", "--porcelain", "--untracked-files=all"), "checkout not clean"
lock = root / "Cargo.lock"
lock_before = hashlib.sha256(lock.read_bytes()).hexdigest()
fixture = Path(__file__).with_name("spawn_mixed.rs").read_bytes()
print("source", HEAD, TREE, "fixture_sha256", hashlib.sha256(fixture).hexdigest(), "lock_sha256", lock_before, flush=True)
subprocess.run(["rustc", "+1.95.0", "--version"], check=True)
subprocess.run(["cargo", "+1.95.0", "--version"], check=True)
path = root / "crates/posix/tests/r244_spawn_mixed.rs"
cmd = ["cargo", "+1.95.0", "test", "--locked", "--offline", "-p", "cyxia-posix", "--features", "full-os", "--target", "x86_64-unknown-linux-gnu", "--test", "r244_spawn_mixed", "--", "--nocapture", "--test-threads=1"]
with path.open("xb") as f:
    f.write(fixture)
try:
    print("argv", repr(cmd), flush=True)
    env = dict(os.environ, RUST_MIN_STACK="16777216")
    status = subprocess.run(cmd, cwd=root, env=env, timeout=600).returncode
    print("cargo_exit", status, flush=True)
finally:
    path.unlink()
    assert hashlib.sha256(lock.read_bytes()).hexdigest() == lock_before
    assert not git("status", "--porcelain", "--untracked-files=all"), "unexpected source change"
sys.exit(status if status >= 0 else 128 - status)
