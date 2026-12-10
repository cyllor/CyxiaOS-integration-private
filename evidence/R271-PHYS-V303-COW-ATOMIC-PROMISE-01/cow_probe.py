#!/usr/bin/env python3
"""Read-only HOST_TEST on exact PR293 linux_vm.rs, not a production patch."""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

EXPECTED_COMMIT = '91d2883bf7551dc92e82d233546441c47eed5c8e'
EXPECTED_TREE = '5fa4c26ea1d1fc926a7f0ad1c048714353ba5b44'
EXPECTED_BLOB = '7a3eac3bc9eb219964ac12225321ef644d80dce7'
EXPECTED_SHA256 = 'b7675730194f54384eb8e8483552b94a344bf06ecb2d9f68b05c3254faff0e1e'
SOURCE = 'crates/kernel-core/src/security/linux_vm.rs'
TESTS = r'''
use linux_vm::{CowPromises, Error};
#[test]
fn r260_fork_conflict_atomic() {
    let mut c = CowPromises::<8>::new(100).unwrap();
    c.share(10, 1, 4).unwrap();
    c.share(20, 1, 4).unwrap();
    c.promise(1, 10, 1, 2).unwrap();
    c.promise(1, 20, 1, 3).unwrap();
    c.promise(2, 20, 1, 1).unwrap();
    let before = c;
    assert_eq!(c.fork(1, 2), Err(Error::Invalid));
    assert_eq!(c, before, "denied fork must leave entire ledger unchanged");
}
#[test]
fn r260_share_overflow() {
    let mut c = CowPromises::<8>::new(u64::MAX).unwrap();
    c.share(10, 1, u64::MAX - 1).unwrap();
    let before = c;
    assert_eq!(c.share(20, 1, 2), Err(Error::NoMemory));
    assert_eq!(c, before);
}
#[test]
fn r260_promise_overflow() {
    let mut c = CowPromises::<8>::new(u64::MAX).unwrap();
    c.share(10, 1, u64::MAX - 1).unwrap();
    let before = c;
    assert_eq!(c.promise(1, 10, 1, 2), Err(Error::NoMemory));
    assert_eq!(c, before);
}
#[test]
fn r260_fork_overflow() {
    let mut c = CowPromises::<8>::new(u64::MAX).unwrap();
    c.share(10, 1, u64::MAX - 3).unwrap();
    c.promise(1, 10, 1, 2).unwrap();
    let before = c;
    assert_eq!(c.fork(1, 2), Err(Error::NoMemory));
    assert_eq!(c, before);
}
#[test]
fn r260_fresh_child_exact_boundary() {
    let mut c = CowPromises::<8>::new(8).unwrap();
    c.share(10, 1, 4).unwrap();
    c.promise(1, 10, 1, 2).unwrap();
    c.fork(1, 2).unwrap();
    assert_eq!(c.physical_pages(), 4);
    assert_eq!(c.promise_pages(), 4);
    assert_eq!(c.subject_promise_pages(2), 2);
    let before = c;
    assert_eq!(c.fork(1, 3), Err(Error::NoMemory));
    assert_eq!(c, before);
}
'''


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ('on', 'off'):
        raise SystemExit('usage: cow_probe.py CHECKOUT on|off')
    root = pathlib.Path(sys.argv[1]).resolve()
    mode = sys.argv[2]
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
    assert git('rev-parse', 'HEAD') == EXPECTED_COMMIT
    assert git('rev-parse', 'HEAD^{tree}') == EXPECTED_TREE
    assert git('rev-parse', 'HEAD:' + SOURCE) == EXPECTED_BLOB
    src = root / SOURCE
    assert git('hash-object', str(src)) == EXPECTED_BLOB
    assert hashlib.sha256(src.read_bytes()).hexdigest() == EXPECTED_SHA256
    print('source', EXPECTED_COMMIT, EXPECTED_TREE, EXPECTED_BLOB, EXPECTED_SHA256, flush=True)
    rustc = ['rustc', '+1.95.0']
    subprocess.run(rustc + ['-vV'], check=True)
    with tempfile.TemporaryDirectory(prefix='cyxia-cow-probe-') as tmp:
        p = pathlib.Path(tmp)
        harness = p / 'probe.rs'
        harness.write_text('#[path = ' + json.dumps(str(src)) + ']\nmod linux_vm;\n' + TESTS, encoding='utf-8')
        binary = p / 'probe'
        argv = rustc + ['--edition=2024', '--target=x86_64-unknown-linux-gnu', '--test', '-C', 'overflow-checks=' + mode, '-C', 'opt-level=' + ('0' if mode == 'on' else '3'), str(harness), '-o', str(binary)]
        print('compile argv:', json.dumps(argv), flush=True)
        build = subprocess.run(argv, timeout=180)
        print('compile_exit:', build.returncode, flush=True)
        if build.returncode:
            return build.returncode
        argv = [str(binary), 'r260_', '--nocapture', '--test-threads=1']
        print('test argv:', json.dumps(argv), flush=True)
        run = subprocess.run(argv, timeout=60)
        print('test_exit:', run.returncode, flush=True)
        return run.returncode

if __name__ == '__main__':
    sys.exit(main())
