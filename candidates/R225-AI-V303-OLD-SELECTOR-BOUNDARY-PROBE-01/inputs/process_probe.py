#!/usr/bin/env python3
"""Read-only old-selector diagnostic. Stage inputs/ privately at exact checkout root."""
import json
import pathlib
import subprocess
import tempfile

CHECKOUT = '5d99b926d7e3c9858c088b8c201cf838ff446d8e'
TREE = 'd7cf6b0d8b5ef974f0dab96fc9edf8b8f7408b3d'
TARGET = 'x86_64-unknown-linux-gnu'
RUST = r'''
use cyxia_ai_runtime::{UserCandidate, user_dispatch_policy, session_process_dispatch_policy};
fn main() {
    let ages = [0,1,15,31,32,33,98,99,100,101,120,u64::MAX];
    let mut count = 0;
    let mut guarded_ties = 0;
    for mode in 0..2 {
        let policy: fn(&[Option<UserCandidate>]) -> _ = if mode == 0 { user_dispatch_policy } else { session_process_dispatch_policy };
        assert!(policy(&[None,None,None]).unwrap().is_none());
        for a in ages { for b in ages { for x in [false,true] { for y in [false,true] {
            let c = [Some(UserCandidate{waiting_ms:a,cpu_bound:x}),None,Some(UserCandidate{waiting_ms:b,cpu_bound:y})];
            let d = policy(&c).unwrap().unwrap();
            assert!(d.index == 0 || d.index == 2);
            assert_eq!(d.model,0x3001);
            let guard = a.max(b) >= 100;
            assert_eq!(format!("{:?}",d.source),if guard {"SafetyGuard"} else {"AiDirect"});
            if guard && a != b { assert_eq!(d.index,if a>b {0} else {2}); }
            if a == b {
                let scored = guard || mode == 0 || a < 32;
                let expected = if scored && x && !y {2} else {0};
                assert_eq!(d.index,expected);
                if guard && x != y { guarded_ties += 1; }
            }
            println!("mode={mode} age0={a} age2={b} bound0={x} bound2={y} index={} source={:?} model={}",d.index,d.source,d.model);
            count += 1;
        }}}}
    }
    assert_eq!(count,1152);
    assert_eq!(guarded_ties,16);
    println!("BASELINE_ONLY cases={count} guarded_mixed_ties={guarded_ties} empty_cases=2");
}
'''

def run(argv, **kwargs):
    print(json.dumps(argv), flush=True)
    p = subprocess.run(argv, **kwargs)
    print('exit_code=' + str(p.returncode), flush=True)
    p.check_returncode()
    return p

def main():
    for rev, expected in [('HEAD', CHECKOUT), ('HEAD^{tree}', TREE)]:
        actual = run(['git','rev-parse',rev], stdout=subprocess.PIPE, text=True).stdout.strip()
        if actual != expected:
            raise SystemExit(f'wrong source identity: {rev}={actual}')
    run(['git','diff','--quiet','HEAD','--'])
    run(['rustc','+1.95.0','-Vv'])
    run(['cargo','+1.95.0','-V'])
    with tempfile.TemporaryDirectory(prefix='cyxia-r225-') as tmp:
        t = pathlib.Path(tmp)
        build = run(['cargo','+1.95.0','build','--locked','--offline','-p','cyxia-ai-runtime','--lib','--target',TARGET,'--target-dir',str(t/'target'),'--message-format=json'],stdout=subprocess.PIPE,text=True)
        print(build.stdout, end='', flush=True)
        libs = [pathlib.Path(f) for line in build.stdout.splitlines() for m in [json.loads(line)] if m.get('reason')=='compiler-artifact' and m.get('target',{}).get('name')=='cyxia_ai_runtime' for f in m.get('filenames',[]) if f.endswith('.rlib')]
        if len(libs) != 1 or not libs[0].is_file():
            raise SystemExit('exactly one actual ai-runtime rlib required')
        src=t/'probe.rs'; src.write_text(RUST,encoding='utf-8'); exe=t/'probe'
        run(['rustc','+1.95.0','--edition=2024','--target',TARGET,'-C','panic=abort','--extern',f'cyxia_ai_runtime={libs[0]}','-L',f'dependency={libs[0].parent}', '-L',f'dependency={libs[0].parent/"deps"}',str(src),'-o',str(exe)])
        run([str(exe)])

if __name__=='__main__':
    main()
