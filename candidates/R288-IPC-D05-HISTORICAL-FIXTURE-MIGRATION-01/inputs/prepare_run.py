#!/usr/bin/env python3
"""Non-integrable R288 fixture migration: exact source + strict artifact + migration.
Do not consume as production candidate. The Owner batch test remains unchanged and HOLD.
"""
import hashlib,json,pathlib,subprocess,sys,tempfile,zipfile
base='9feb227e84c753ea39db4c03a7281b69288837a9'
base_tree='758bbc700fe913e6c49f2cdd93e72592c895022b'
prior_tree='b6677d6aebe5fecf5d61af99d598c4545fcdaeba'
expected='9cd9c5cf8422dd3675c62ae7abdf2a3478c707ef'
archive,script,out=[pathlib.Path(x).resolve() for x in sys.argv[1:]]
H=lambda b: hashlib.sha256(b).hexdigest()
def git(*a,cwd=None): return subprocess.check_output(['git',*a],cwd=cwd)
assert git('rev-parse','HEAD').decode().strip()==base
assert git('rev-parse','HEAD^{tree}').decode().strip()==base_tree
assert not git('status','--porcelain','--untracked-files=all')
assert H(archive.read_bytes())=='37905a19150687b622e2dd65a65332e0f0212ab109c41773b82644e093b4503b'
assert H(script.read_bytes())=='6bb9fd2d869ef1cc09ea7443925580cc45045295e6515a810f395c6d4020f2ab'
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert z.read('test-tree.txt').decode().strip()==prior_tree
    patch=z.read('green.diff')
out.mkdir(parents=True,exist_ok=False)
(out/'prior.diff').write_bytes(patch)
(out/'source.txt').write_text(base+'\n'+base_tree+'\n')
(out/'rust.txt').write_bytes(subprocess.check_output(['rustc','+1.95.0','-vV']))
(out/'cargo.txt').write_bytes(subprocess.check_output(['cargo','+1.95.0','-V']))
owner='crates/kernel-core/src/control_plane/d05_owner_v0199.rs'
ipc='crates/kernel-core/tests/v0301_ipc_notify.rs'
contract='crates/kernel-core/tests/d05_transition_effect.rs'
allowed={owner,ipc,contract}
with tempfile.TemporaryDirectory(prefix='d05-migrate-') as temp:
    w=pathlib.Path(temp)/'source'
    git('worktree','add','--detach',str(w),base)
    try:
        git('apply','--check','--index',str(out/'prior.diff'),cwd=w)
        git('apply','--index',str(out/'prior.diff'),cwd=w)
        assert git('write-tree',cwd=w).decode().strip()==prior_tree
        before=(w/owner).read_bytes()
        subprocess.run([sys.executable,'-B',str(script),str(w)],check=True)
        assert (w/owner).read_bytes()==before
        assert set(git('diff','--name-only',cwd=w).decode().splitlines())=={ipc,contract}
        git('add','--',*sorted(allowed),cwd=w)
        git('diff','--cached','--check',cwd=w)
        assert set(git('diff','--cached','--name-only',cwd=w).decode().splitlines())==allowed
        tree=git('write-tree',cwd=w).decode().strip()
        assert tree==expected,tree
        (out/'test-tree.txt').write_text(tree+'\n')
        (out/'actual.diff').write_bytes(git('diff','--cached','--full-index','--binary',cwd=w))
        results={}
        for target in ('v0301_ipc_notify','d05_transition_effect'):
            cmd=['timeout','--kill-after=10s','480','cargo','+1.95.0','test','--locked','--offline','-p','cyxia-kernel-core','--features','v0301-candidate,v0302-candidate','--test',target,'--','--nocapture','--test-threads=1']
            (out/(target+'.command')).write_text(json.dumps(cmd)+'\n')
            with (out/(target+'.log')).open('wb') as f:
                code=subprocess.run(cmd,cwd=w,stdout=f,stderr=subprocess.STDOUT).returncode
            (out/(target+'.exit')).write_text(str(code)+'\n')
            results[target]=code
        (out/'summary.json').write_text(json.dumps({'exit_codes':results,'owner_batch_contract':'HOLD_UNCHANGED_NOT_RUN','product_verdict':'NOT_RUN','integrable':False},indent=2)+'\n')
        assert all(x==0 for x in results.values()),results
    finally:
        git('worktree','remove','--force',str(w))
