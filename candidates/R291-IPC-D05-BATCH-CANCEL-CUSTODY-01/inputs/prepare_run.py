#!/usr/bin/env python3
"""Read-only diagnostic overlay; requires exact R291 artifact and source."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import zipfile

BASE = '9feb227e84c753ea39db4c03a7281b69288837a9'
BASE_TREE = '758bbc700fe913e6c49f2cdd93e72592c895022b'
PRIOR_TREE = '71ee3d2f3c89fc4a7126517b8c90c8c7ed0ddeee'
TEST_TREE = '1b832e600fbc263b8a2660005ddbfc94c0bf1177'
PATH = 'crates/kernel-core/tests/d05_transition_effect.rs'
archive, fixture, out = map(lambda s: Path(s).resolve(), sys.argv[1:])
out.mkdir(parents=True, exist_ok=False)

def sha(b):
    return hashlib.sha256(b).hexdigest()

def git(cwd, *args):
    return sp.check_output(['git', *args], cwd=cwd).decode().strip()

root = Path(git(Path.cwd(), 'rev-parse', '--show-toplevel'))
assert git(root, 'rev-parse', 'HEAD') == BASE
assert git(root, 'rev-parse', 'HEAD^{tree}') == BASE_TREE
assert sha(archive.read_bytes()) == '007025143a138cb883de6ff9575cf203f99c574447e47a6d870da604e65dd1c0'
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert z.read('raw/test-tree.txt').decode().strip() == PRIOR_TREE
    patch = z.read('raw/actual.diff')
assert sha(patch) == '9dceab85f7029410a71fe8ba8131f719594dc2eed9a4122792411117ac04327f'
assert sha(fixture.read_bytes()) == '34a938a067dddb9d951163a21f7602df126f2bbaa9e46a1b12cf5bf81e8c1764'
(out / 'prior.diff').write_bytes(patch)
with tempfile.TemporaryDirectory(prefix='d05-batch-') as temp:
    work = Path(temp) / 'source'
    git(root, 'worktree', 'add', '--detach', str(work), BASE)
    try:
        git(work, 'apply', '--index', str(out / 'prior.diff'))
        assert git(work, 'write-tree') == PRIOR_TREE
        assert git(work, 'hash-object', PATH) == 'e26a467b960bbc1652f2ae9bd51128703afba3ed'
        with (work / PATH).open('ab') as f:
            f.write(fixture.read_bytes())
        git(work, 'add', PATH)
        git(work, 'diff', '--cached', '--check')
        assert git(work, 'write-tree') == TEST_TREE
        (out / 'actual.diff').write_bytes(sp.check_output(['git', 'diff', '--cached', '--full-index'], cwd=work))
        (out / 'source.txt').write_text(BASE + '\n' + BASE_TREE + '\n')
        (out / 'test-tree.txt').write_text(TEST_TREE + '\n')
        for name, cmd in [('rust.txt', ['rustc', '+1.95.0', '-vV']), ('cargo.txt', ['cargo', '+1.95.0', '-V'])]:
            (out / name).write_bytes(sp.check_output(cmd, cwd=work))
        cmd = ['timeout', '--kill-after=10s', '480', 'cargo', '+1.95.0', 'test', '--locked', '--offline', '-p', 'cyxia-kernel-core', '--features', 'v0301-candidate,v0302-candidate', '--test', 'd05_transition_effect', '--', 'batch_cancel_custody_', '--nocapture', '--test-threads=1']
        (out / 'command.json').write_text(json.dumps(cmd) + '\n')
        env = dict(os.environ, CARGO_TARGET_DIR=str(Path(temp) / 'target'))
        with (out / 'cancel.log').open('wb') as log:
            result = sp.run(cmd, cwd=work, env=env, stdout=log, stderr=sp.STDOUT)
        (out / 'exit.txt').write_text(str(result.returncode) + '\n')
        sys.exit(result.returncode)
    finally:
        git(root, 'worktree', 'remove', '--force', str(work))
