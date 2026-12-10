#!/usr/bin/env python3
"""Prepare the exact historical guarded diagnostic tree, then a test-only overlay.
Run only in a fresh isolated checkout of the assigned base; never commit or push.
"""
import hashlib, pathlib, subprocess, sys, zipfile
base='9feb227e84c753ea39db4c03a7281b69288837a9'
base_tree='758bbc700fe913e6c49f2cdd93e72592c895022b'
guarded_tree='6388ca84d7b008c82f2207b2fe2a480031faa896'
expected_tree='d7d8a3e6253df240558a6aaa13aa1c4c29fdab6f'
archive_digest='f2b1151b51d6dea4f7fca57d89b0e3822e97d5365c228871eb19414ca578f9e6'
archive, tail, out=map(pathlib.Path, sys.argv[1:])
archive=archive.resolve();tail=tail.resolve();out=out.resolve()
H=lambda b:hashlib.sha256(b).hexdigest()
def git(*args): return subprocess.check_output(['git',*args])
assert git('rev-parse','HEAD').decode().strip()==base
assert git('rev-parse','HEAD^{tree}').decode().strip()==base_tree
assert not git('status','--porcelain','--untracked-files=all')
assert H(archive.read_bytes())==archive_digest
assert H(tail.read_bytes())=='65d57e43e81a7d55dfa21af0758c4e0e30248d4ff0e4d71b25e519db32776c8b'
out.mkdir(parents=True,exist_ok=False)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert z.read('guarded-tree.txt').decode().strip()==guarded_tree
    patch=z.read('guarded.diff')
    assert H(patch)=='27fb39fd6ce7b11ab13f17b18c51b5f93cf7a3bac14716a2f9755be31c629096'
    (out/'historical-guarded.diff').write_bytes(patch)
    assert z.read('guarded-exit.txt').strip()==b'0'
    assert z.read('regression-exit.txt').strip()==b'0'
    original=z.read('pr247-test.rs')
subprocess.run(['git','apply','--check','--index',str(out/'historical-guarded.diff')],check=True)
subprocess.run(['git','apply','--index',str(out/'historical-guarded.diff')],check=True)
assert git('write-tree').decode().strip()==guarded_tree
p=pathlib.Path('crates/kernel-core/tests/d05_transition_effect.rs')
assert p.read_bytes()==original
p.write_bytes(original+b'\n'+tail.read_bytes())
git('add','--',str(p))
allowed={'crates/kernel-core/src/control_plane/d05_owner_v0199.rs','crates/kernel-core/tests/v0301_ipc_notify.rs',str(p)}
assert set(git('diff','--cached','--name-only').decode().splitlines())==allowed
subprocess.run(['git','diff','--cached','--check'],check=True)
assert git('write-tree').decode().strip()==expected_tree
(out/'actual-source.txt').write_bytes(git('rev-parse','HEAD')+git('write-tree'))
(out/'actual-patch.diff').write_bytes(git('diff','--cached','--full-index','--binary'))
(out/'fixture.sha256').write_text(H(p.read_bytes())+'\n')
