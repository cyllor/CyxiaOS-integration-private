#!/usr/bin/env python3
"""Read-only characterization on an isolated, exact PR checkout; no tracked changes."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

HEAD = '71b594ce58418df8715a64bf25a0deefb46ba994'
TREE = 'ff023785c56051d907c7a6ca92afa7234a0918af'
BLOBS = {
    'crates/posix/src/futex.rs': '180f9a1ff58754ee2deee47b0928f4cae0961d40',
    'crates/posix/src/lib.rs': 'b5e15dcb55b7fe437b11196c862ed6e19135322b',
    'crates/posix/Cargo.toml': '64c6b5c66e2cd8e3427b40222670b6d981000c2c',
    'Cargo.lock': '446b501726f62d157e4c790ec96c7c3908adb448',
}
NAMES = {
    'delayed_numeric_exit_after_tid_reuse',
    'delayed_numeric_migration_after_tid_reuse',
    'unregistered_numeric_wait_then_register_same_tid',
    'old_ticket_control_across_tid_reuse',
}
ROOT = Path(os.environ['CYXIA_SOURCE_DIR']).resolve(strict=True)
FIXTURE = Path(__file__).with_name('tid_identity.rs').read_bytes()
TARGET = 'r313_cpu_tid_identity_probe'
DEST = ROOT / 'crates/posix/tests' / (TARGET + '.rs')

def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()

def verify():
    assert git('rev-parse', 'HEAD') == HEAD
    assert git('rev-parse', 'HEAD^{tree}') == TREE
    assert not git('status', '--porcelain', '--untracked-files=all')
    for p, expected in BLOBS.items():
        raw = (ROOT / p).read_bytes()
        assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == expected, p

verify()
assert DEST.parent.is_dir() and not DEST.parent.is_symlink()
assert not DEST.exists() and not DEST.is_symlink()
assert git('ls-files', '--', str(DEST.relative_to(ROOT))) == ''
print('checkout', HEAD, TREE, flush=True)
print('fixture_sha256', hashlib.sha256(FIXTURE).hexdigest(), flush=True)
for tool in ('rustc', 'cargo'):
    print(subprocess.check_output([tool, '+1.95.0', '-V'], cwd=ROOT, text=True), flush=True)
cmd = ['cargo', '+1.95.0', 'test', '--locked', '--offline', '--target',
       'x86_64-unknown-linux-gnu', '-p', 'cyxia-posix', '--features',
       'futex-candidate', '--test', TARGET]
created = False
rc = 1
try:
    with DEST.open('xb') as out:
        created = True
        out.write(FIXTURE)
    discover = cmd + ['--', '--list']
    print('discovery_argv', discover, flush=True)
    r = subprocess.run(discover, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=240)
    print(r.stdout, end='', flush=True)
    print('discovery_exit', r.returncode, flush=True)
    if r.returncode:
        sys.exit(r.returncode)
    actual = [line.removesuffix(': test') for line in r.stdout.splitlines() if line.endswith(': test')]
    assert len(actual) == len(NAMES) and set(actual) == NAMES, actual
    run = cmd + ['--', '--nocapture', '--test-threads=1']
    print('test_argv', run, flush=True)
    r = subprocess.run(run, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=240)
    print(r.stdout, end='', flush=True)
    rc = r.returncode
    print('test_exit', rc, flush=True)
    if rc == 0:
        assert '4 passed; 0 failed; 0 ignored' in r.stdout
finally:
    if created:
        DEST.unlink()
    verify()
    print('source_after', HEAD, TREE, flush=True)
sys.exit(rc)
