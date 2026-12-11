import hashlib, json, pathlib, subprocess, tempfile

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

root = pathlib.Path.cwd()
head = '528f537a1755703708734a7b108d0bd4a7314be3'
tree = 'b00a2ce76b21767e8c0caaa7f6beff612df408f0'
assert git('rev-parse', 'HEAD') == head
assert git('rev-parse', 'HEAD^{tree}') == tree
assert not git('status', '--porcelain', '--untracked-files=all')
for path, blob in {
    'crates/posix/src/shared_memory.rs': 'ceb8094026b4b08f32d938526f10a80f7d5dc8d8',
    'crates/kernel-core/src/grants.rs': '9889f457c8219ecf342be3a0e22dd7682edd1d1b',
    'kernel/src/desktop/memory/shared_memory.rs': '3a9161c49e76952342417e0101225a6ae08aebca',
}.items():
    assert git('hash-object', path) == blob
probe = pathlib.Path(__file__).resolve().with_name('probe.rs')
print('fixture_sha256', hashlib.sha256(probe.read_bytes()).hexdigest(), flush=True)
subprocess.run(['rustc', '+1.95.0', '-Vv'], check=True)
subprocess.run(['cargo', '+1.95.0', '-V'], check=True)
target = 'x86_64-unknown-linux-gnu'
try:
    with tempfile.TemporaryDirectory(prefix='ipc-reclaim-') as tmp:
        command = ['cargo', '+1.95.0', 'build', '--locked', '--offline', '--target', target,
                   '--target-dir', tmp, '-p', 'cyxia-posix', '-p', 'cyxia-kernel-core', '-p', 'cyxia-contracts', '--message-format=json-render-diagnostics']
        print('build_argv', json.dumps(command), flush=True)
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        libs = {}
        for line in proc.stdout:
            print(line, end='', flush=True)
            try: item = json.loads(line)
            except ValueError: continue
            if item.get('reason') == 'compiler-artifact':
                name = item['target']['name'].replace('-', '_')
                if name in ('cyxia_posix', 'cyxia_kernel_core', 'cyxia_contracts'):
                    for filename in item['filenames']:
                        if filename.endswith('.rlib'): libs[name] = filename
        code = proc.wait()
        print('build_exit', code, flush=True)
        if code: raise SystemExit(code)
        assert set(libs) == {'cyxia_posix', 'cyxia_kernel_core', 'cyxia_contracts'}
        binary = pathlib.Path(tmp) / 'probe'
        command = ['rustc', '+1.95.0', '--edition=2024', '--target', target, '-C', 'panic=abort', '-L', 'dependency=' + str(pathlib.Path(tmp) / target / 'debug' / 'deps')]
        for name, filename in sorted(libs.items()): command += ['--extern', name + '=' + filename]
        command += [str(probe), '-o', str(binary)]
        print('compile_argv', json.dumps(command), flush=True)
        subprocess.run(command, check=True)
        result = subprocess.run([str(binary)])
        print('probe_exit', result.returncode, flush=True)
        raise SystemExit(result.returncode)
finally:
    assert git('rev-parse', 'HEAD') == head
    assert git('rev-parse', 'HEAD^{tree}') == tree
    assert not git('status', '--porcelain', '--untracked-files=all')
