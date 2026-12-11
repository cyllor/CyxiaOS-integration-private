"""Run only in an isolated runner checkout; never change a repository ref."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

checkout = '70184f3824e7130fca632f3a38eb2eab2a24e643'
tree = 'ab947bf29a013f0c42e5daa6f06a9960418cc0c7'
root = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip())
def git(*args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
if git('rev-parse', 'HEAD') != checkout or git('rev-parse', 'HEAD^{tree}') != tree or git('status', '--porcelain'):
    raise SystemExit('REFUSE: exact clean isolated checkout required')
fixture = Path(__file__).with_name('futex_diagnostics.rs').read_bytes()
print('fixture sha256:', hashlib.sha256(fixture).hexdigest(), flush=True)
path = root / 'crates/posix/tests/r260_futex_diagnostics.rs'
with path.open('xb') as handle:
    handle.write(fixture)
try:
    cmd = ['cargo', 'test', '--locked', '--offline', '-p', 'cyxia-posix', '--features', 'futex-candidate', '--test', 'r260_futex_diagnostics', '--', '--test-threads=1']
    print('argv:', cmd, flush=True)
    rc = subprocess.run(cmd, cwd=root, env={**os.environ, 'CARGO_INCREMENTAL':'0'}).returncode
finally:
    path.unlink()
    if git('status', '--porcelain'):
        raise SystemExit('REFUSE: unexpected tracked/untracked source change after diagnostic')
sys.exit(rc)
