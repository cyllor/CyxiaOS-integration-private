import hashlib, json, pathlib, subprocess, tempfile

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

head='528f537a1755703708734a7b108d0bd4a7314be3'
tree='b00a2ce76b21767e8c0caaa7f6beff612df408f0'
def clean():
    assert git('rev-parse','HEAD')==head
    assert git('rev-parse','HEAD^{tree}')==tree
    assert not git('status','--porcelain','--untracked-files=all')
clean()
for path, blob in {
    'kernel/src/desktop/user/unix.rs':'5978e644bd0c6576354f615f58a192d43eeaedf1',
    'crates/posix/src/unix.rs':'46223064ff19c3bea1e655fed223594e826a8a8a',
    'crates/posix/src/ancillary.rs':'04fa027e0ff1af1bdfc7aed3ff850925be9f0279',
    'kernel/src/desktop/user/linux.rs':'f6e3e028846183f6c971a70ef6e3c71a68538291',
}.items():
    assert git('hash-object',path)==blob
source=pathlib.Path('kernel/src/desktop/user/unix.rs').read_text()
start=source.index('pub(super) fn read(')
end=source.index('\npub(super) fn close(',start)
actual=source[start:end].replace('pub(super) fn read(', 'fn read(',1)
fixture=pathlib.Path(__file__).with_name('probe.rs').read_text()
assert fixture.count('// EXACT_READ_INSERT')==1
content=fixture.replace('// EXACT_READ_INSERT',actual)
print('actual_read_sha256',hashlib.sha256(source[start:end].encode()).hexdigest(),flush=True)
print('generated_fixture_sha256',hashlib.sha256(content.encode()).hexdigest(),flush=True)
example=pathlib.Path('crates/posix/examples/r316_ipc_read_prefix_probe.rs')
assert not example.exists()
created_dir=not example.parent.exists()
if created_dir: example.parent.mkdir()
try:
    with example.open('x') as f: f.write(content)
    with tempfile.TemporaryDirectory(prefix='ipc-read-prefix-') as tmp:
        cmd=['cargo','+1.95.0','run','--locked','--offline','--target','x86_64-unknown-linux-gnu','--target-dir',tmp,'-p','cyxia-posix','--example','r316_ipc_read_prefix_probe']
        print('argv',json.dumps(cmd),flush=True)
        subprocess.run(['rustc','+1.95.0','-Vv'],check=True)
        subprocess.run(['cargo','+1.95.0','-V'],check=True)
        rc=subprocess.run(cmd,timeout=840).returncode
        print('exit',rc,flush=True)
        raise SystemExit(rc)
finally:
    example.unlink(missing_ok=True)
    if created_dir: example.parent.rmdir()
    clean()
