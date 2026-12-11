"""Proposed isolated component diagnostic; not an acceptance oracle."""
import hashlib, json, os, pathlib, re, subprocess, sys, tempfile

HEAD = '474e9f83568b3282eb35ba51d0e1ec1b75082cdc'
TREE = '804d2ad261df5c28298a49b54888c6a564f48ce2'
FEATURES = 'linux-elf,futex-candidate,fd-ofd-candidate,lac-gap3-candidate'
TARGET = 'x86_64-unknown-linux-gnu'
RUST = r'''
use cyxia_posix::credentials::{Credentials, UNCHANGED};
use cyxia_posix::seccomp::capability_view::{CapabilityState, CapView};

#[test]
fn temporary_uid_switch_without_refresh_is_observational() {
    let mut c = Credentials::root();
    let s = CapabilityState::from_credentials(&c);
    c.setresuid(1000, 1000, 0).unwrap();
    assert_eq!(s.capget(&c), CapView::empty());
    assert!(!s.authorize(&c, 21));
    c.setresuid(UNCHANGED, 0, UNCHANGED).unwrap();
    assert!(s.authorize(&c, 21));
}

#[test]
fn explicit_refresh_prevents_restoring_removed_view_bits() {
    let mut c = Credentials::root();
    let mut s = CapabilityState::from_credentials(&c);
    c.setresuid(1000, 1000, 0).unwrap();
    s.refresh(&c);
    assert_eq!(s.capget(&c), CapView::empty());
    c.setresuid(UNCHANGED, 0, UNCHANGED).unwrap();
    assert_eq!(s.capget(&c), CapView::empty());
    assert!(!s.authorize(&c, 21));
}

#[test]
fn permanent_drop_cannot_restore_saved_uid() {
    let mut c = Credentials::root();
    let s = CapabilityState::from_credentials(&c);
    c.setuid(1000).unwrap();
    assert!(c.setresuid(UNCHANGED, 0, UNCHANGED).is_err());
    assert_eq!(s.capget(&c), CapView::empty());
    assert!(!s.authorize(&c, 21));
}
'''

def run(argv, cwd, env):
    print('ARGV', json.dumps(argv), flush=True)
    p = subprocess.run(argv, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE)
    print(p.stdout, end='', flush=True)
    print('EXIT', p.returncode, flush=True)
    p.check_returncode()
    return p.stdout

repo = pathlib.Path(sys.argv[1]).resolve(strict=True)
env = os.environ.copy()
assert run(['git','rev-parse','HEAD','HEAD^{tree}'], repo, env).splitlines() == [HEAD, TREE]
assert not run(['git','status','--porcelain','--untracked-files=all'], repo, env).strip()
for path, blob in [('crates/posix/src/seccomp/capability_view.rs','bca9b7e6df9159da4b9730eb8ce94659e4103262'),('crates/posix/src/credentials.rs','1af654a9a2a2010b49e51ec406a88f510337be04')]:
    assert run(['git','hash-object',path], repo, env).strip() == blob
with tempfile.TemporaryDirectory(prefix='f13-uid-probe-') as tmp:
    d = pathlib.Path(tmp)
    env['CARGO_TARGET_DIR'] = str(d / 'target')
    run(['rustc','+1.95.0','-vV'], repo, env)
    run(['cargo','+1.95.0','--version'], repo, env)
    out = run(['cargo','+1.95.0','build','--locked','--offline','-p','cyxia-posix','--target',TARGET,'--features',FEATURES,'--message-format=json'], repo, env)
    libs = []
    for line in out.splitlines():
        obj = json.loads(line)
        if obj.get('reason') == 'compiler-artifact' and obj['target']['name'] == 'cyxia_posix' and 'lib' in obj['target']['kind']:
            libs.extend(pathlib.Path(f) for f in obj['filenames'] if f.endswith('.rlib'))
    assert len(libs) == 1
    lib = libs[0]
    source = d / 'probe.rs'
    source.write_text(RUST, encoding='utf-8')
    exe = d / 'probe'
    deps = d / 'target' / TARGET / 'debug' / 'deps'
    run(['rustc','+1.95.0','--edition=2021','--test','--target',TARGET,str(source),'--extern',f'cyxia_posix={lib}','-L',f'dependency={deps}','-o',str(exe)], repo, env)
    for f in (lib, exe):
        print('ARTIFACT', f.name, f.stat().st_size, hashlib.sha256(f.read_bytes()).hexdigest(), flush=True)
    result = run([str(exe),'--nocapture','--test-threads=1'], repo, env)
    assert re.search(r'test result: ok\. 3 passed; 0 failed; 0 ignored;', result)
assert not run(['git','status','--porcelain','--untracked-files=all'], repo, env).strip()
print('COMPONENT_DIAGNOSTIC_ONLY; NO_NATIVE_AUTHORITY_OR_FORMAL_VERDICT')
