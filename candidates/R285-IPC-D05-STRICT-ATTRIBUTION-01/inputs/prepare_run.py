#!/usr/bin/env python3
"""Non-integrable D05 receipt attribution RED/GREEN, on dedicated clean checkout."""
import hashlib, pathlib, subprocess, sys, tempfile, zipfile
base='9feb227e84c753ea39db4c03a7281b69288837a9'
base_tree='758bbc700fe913e6c49f2cdd93e72592c895022b'
prior_tree='d7d8a3e6253df240558a6aaa13aa1c4c29fdab6f'
expected={'red':'717f4061e18b05b33487781dd34b4d176da76b92','green':'b6677d6aebe5fecf5d61af99d598c4545fcdaeba'}
archive,fixture,out=[pathlib.Path(p).resolve() for p in sys.argv[1:]]
H=lambda b:hashlib.sha256(b).hexdigest()
def git(*a,cwd=None): return subprocess.check_output(['git',*a],cwd=cwd)
assert git('rev-parse','HEAD').decode().strip()==base
assert git('rev-parse','HEAD^{tree}').decode().strip()==base_tree
assert not git('status','--porcelain','--untracked-files=all')
assert H(archive.read_bytes())=='0bbefcdb2735aca2a4c8a029ace64f629d30a2b85710385444c0dfba9895e0e9'
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert z.read('final-tree.txt').decode().strip()==prior_tree
    patch=z.read('final-patch.diff')
    assert H(patch)=='0c3157745348ae4ac3713117a757a3e58f315d4d1dd34253882db4e7a47a7853'
out.mkdir(parents=True,exist_ok=False)
(out/'prior.diff').write_bytes(patch)
(out/'source.txt').write_text(base+'\n'+base_tree+'\n')
(out/'rust.txt').write_bytes(subprocess.check_output(['rustc','+1.95.0','-vV']))
(out/'cargo.txt').write_bytes(subprocess.check_output(['cargo','+1.95.0','-V']))
owner='crates/kernel-core/src/control_plane/d05_owner_v0199.rs'
test='crates/kernel-core/tests/d05_transition_effect.rs'
allowed={owner,test,'crates/kernel-core/tests/v0301_ipc_notify.rs'}
old='''            if let Some(w) = self.work.as_mut()
                && w.effect.is_none()
                && key.version == w.version
                && reserved >= w.accepted
                && reserved < w.until
            {
                w.effect = Some((ActionStatus::Applied, now));
            }'''
new='''            // Completing an accepted receive discharges custody, not a fresh
            // send-admission effect. Do not synthesize or replace APPLIED.
            // Batch-only effect attribution remains a separate obligation.'''
for phase in ('red','green'):
    with tempfile.TemporaryDirectory(prefix='d05-attribution-') as temp:
        w=pathlib.Path(temp)/'source'
        git('worktree','add','--detach',str(w),base)
        try:
            git('apply','--check','--index',str(out/'prior.diff'),cwd=w)
            git('apply','--index',str(out/'prior.diff'),cwd=w)
            assert git('write-tree',cwd=w).decode().strip()==prior_tree
            p=w/test; p.write_bytes(p.read_bytes()+b'\n'+fixture.read_bytes())
            if phase=='green':
                p=w/owner; s=p.read_text()
                a='        let (_, old, reserved) = a.inflight.ok_or(Error::Stale)?;'
                b='        let (_, old, _) = a.inflight.ok_or(Error::Stale)?;'
                assert s.count(a)==1 and s.count(old)==1
                p.write_text(s.replace(a,b).replace(old,new))
            git('add','--',*sorted(allowed),cwd=w)
            git('diff','--cached','--check',cwd=w)
            assert set(git('diff','--cached','--name-only',cwd=w).decode().splitlines())==allowed
            tree=git('write-tree',cwd=w).decode().strip()
            assert tree==expected[phase],(phase,tree)
            (out/(phase+'.tree')).write_text(tree+'\n')
            (out/(phase+'.actual.diff')).write_bytes(git('diff','--cached','--full-index','--binary',cwd=w))
            cmd=['timeout','--kill-after=10s','480','cargo','+1.95.0','test','--locked','--offline','-p','cyxia-kernel-core','--features','v0301-candidate,v0302-candidate','--test','d05_transition_effect','--','strict_attribution_','--nocapture','--test-threads=1']
            import json
            (out/(phase+'.command')).write_text(json.dumps(cmd)+'\n')
            with (out/(phase+'.log')).open('wb') as f:
                code=subprocess.run(cmd,cwd=w,stdout=f,stderr=subprocess.STDOUT).returncode
            (out/(phase+'.exit')).write_text(str(code)+'\n')
            log=(out/(phase+'.log')).read_text(errors='replace')
            if phase=='red':
                assert code==101 and '1 passed; 2 failed' in log
                for name in ('strict_attribution_same_policy_receive_is_not_applied','strict_attribution_cross_lease_receive_keeps_custody_not_applied'):
                    assert 'test '+name+' ... FAILED' in log or (name in log and 'FAILED' in log)
                assert 'strict_attribution_original_send_receipt_survives_receive ... ok' in log
                assert 'Ok(99)' in log and 'Err(NotReady)' in log
            else:
                assert code==0 and '3 passed; 0 failed' in log
        finally:
            git('worktree','remove','--force',str(w))
