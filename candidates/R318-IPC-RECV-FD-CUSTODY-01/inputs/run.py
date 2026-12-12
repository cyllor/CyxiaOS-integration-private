import hashlib, json, pathlib, subprocess, tempfile

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

head='e9c584dc3478dde11da95648e78abecdc46548b1'
tree='e59bd2d1ecdcc5ce90d96a8d4b3b4db1981fb969'
def clean():
    assert git('rev-parse','HEAD')==head
    assert git('rev-parse','HEAD^{tree}')==tree
    assert not git('status','--porcelain','--untracked-files=all')
clean()
for path, blob in {
    'kernel/src/desktop/user/event.rs':'dd4c5062622c377fb2de48a9d70f11e0c04c0dc5',
    'kernel/src/desktop/user/unix.rs':'5978e644bd0c6576354f615f58a192d43eeaedf1',
    'crates/posix/src/ancillary/socket.rs':'66bf6cb45c89ec492c1acbf97a162ffd51165179',
    'kernel/src/desktop/user/objects.rs':'2a0b36a7e1b63c020c7f97167fb50952180d5208',
    'crates/posix/src/open_description.rs':'5fd0bddbfadb6670a7ca3a51c92f610b4c1bfb56',
    'crates/posix/src/unix.rs':'46223064ff19c3bea1e655fed223594e826a8a8a',
    'crates/posix/src/ancillary.rs':'04fa027e0ff1af1bdfc7aed3ff850925be9f0279',
    'kernel/src/desktop/user/linux.rs':'f6e3e028846183f6c971a70ef6e3c71a68538291',
}.items():
    assert git('hash-object',path)==blob
source=pathlib.Path('kernel/src/desktop/user/event.rs').read_text()
start=source.index('super::unix::with(|s| {\n                s.read_message(')
end=source.index('\n        };\n        if writing && result',start)
actual=source[start:end]
assert actual.count('self.process.receive_rights(')==1
assert actual.count('super::objects::release(fs, item)?;')==1
fixture=pathlib.Path(__file__).with_name('probe.rs').read_text()
assert fixture.count('// EXACT_RECV_INSERT')==1
content=fixture.replace('// EXACT_RECV_INSERT',actual)
print('actual_recv_sha256',hashlib.sha256(actual.encode()).hexdigest(),flush=True)
print('generated_fixture_sha256',hashlib.sha256(content.encode()).hexdigest(),flush=True)
example=pathlib.Path('crates/posix/examples/r318_ipc_recv_custody_probe.rs')
assert not example.exists()
created_dir=not example.parent.exists()
if created_dir: example.parent.mkdir()
try:
    with example.open('x') as f: f.write(content)
    with tempfile.TemporaryDirectory(prefix='ipc-recv-custody-') as tmp:
        cmd=['cargo','+1.95.0','run','--locked','--offline','--target','x86_64-unknown-linux-gnu','--target-dir',tmp,'-p','cyxia-posix','--example','r318_ipc_recv_custody_probe']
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
