#!/usr/bin/env python3
"""Run only in an authorized isolated exact-base checkout; no remote actions."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = '91d2883bf7551dc92e82d233546441c47eed5c8e'
TREE = '5fa4c26ea1d1fc926a7f0ad1c048714353ba5b44'
BLOBS = {
    'crates/posix/src/futex.rs': '37cb403aef003ee9f2ef2cf49c9b60478efd0dda',
    'crates/posix/src/lib.rs': 'e4f12b50ccec5ff26fbc2c0729003ef35f82899e',
    'crates/posix/Cargo.toml': 'c429079e5fbb2223718c3f944c47809e833c58d5',
    'Cargo.lock': '446b501726f62d157e4c790ec96c7c3908adb448',
}
NAME = 'r286_futex_exit_binding'
REL = f'crates/posix/tests/{NAME}.rs'
FIXTURE = Path(__file__).with_name(f'{NAME}.rs')
ARGV = ['cargo', '+1.95.0', 'test', '--locked', '--offline', '--target',
        'x86_64-unknown-linux-gnu', '-p', 'cyxia-posix', '--features',
        'futex-candidate', '--test', NAME, '--', '--nocapture', '--test-threads=1']


def main():
    data = FIXTURE.read_bytes()
    if sys.argv[1:] == ['--describe']:
        print(json.dumps({'status': 'NOT_RUN', 'base': BASE, 'tree': TREE,
                          'fixture': REL, 'fixture_bytes': len(data),
                          'fixture_sha256': hashlib.sha256(data).hexdigest(),
                          'argv': ARGV, 'preimages': BLOBS}, indent=2))
        return 0
    if len(sys.argv) != 2:
        raise SystemExit('usage: run_diagnostic.py --describe | ISOLATED_CHECKOUT')
    root = Path(sys.argv[1]).resolve(strict=True)
    def git(*args, env=None):
        return subprocess.check_output(['git', '-C', str(root), *args],
                                       text=True, env=env).strip()
    def check():
        if (git('rev-parse', '--show-toplevel') != str(root)
                or git('rev-parse', 'HEAD') != BASE
                or git('rev-parse', 'HEAD^{tree}') != TREE
                or git('status', '--porcelain', '--untracked-files=all')):
            raise SystemExit('REFUSE: exact clean isolated checkout required')
        for p, expected in BLOBS.items():
            if git('hash-object', '--', p) != expected:
                raise SystemExit(f'REFUSE: preimage changed: {p}')
    check()
    path = root / REL
    if not path.parent.is_dir() or path.exists():
        raise SystemExit('REFUSE: missing fixture directory or target already exists')
    with path.open('xb') as f:
        f.write(data)
    try:
        with tempfile.TemporaryDirectory(prefix='r286-index-') as tmp:
            env = {**os.environ, 'GIT_INDEX_FILE': str(Path(tmp) / 'index')}
            git('read-tree', 'HEAD', env=env)
            git('add', '--', REL, env=env)
            test_tree = git('write-tree', env=env)
        print(json.dumps({'base': BASE, 'source_tree': TREE, 'test_tree': test_tree,
                          'fixture_sha256': hashlib.sha256(data).hexdigest(),
                          'argv': ARGV}, ensure_ascii=False), flush=True)
        with tempfile.TemporaryDirectory(prefix='r286-target-') as target:
            result = subprocess.run(ARGV, cwd=root, timeout=600,
                                    env={**os.environ, 'CARGO_INCREMENTAL': '0',
                                         'CARGO_TARGET_DIR': target})
        print(f'actual_exit_code={result.returncode}', flush=True)
        return result.returncode
    finally:
        path.unlink()
        check()


if __name__ == '__main__':
    sys.exit(main())
