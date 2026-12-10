#!/usr/bin/env python3
"""Historical UART replay on byte-verified current native pipe helper, actual regular-file stderr.
Not QEMU; tests output custody after the helper returns, not product behavior.
"""
import argparse, ast, contextlib, ctypes, hashlib, json, os, re, select, signal, subprocess, sys, time, zipfile
from pathlib import Path
from types import SimpleNamespace
SRC='github-actions-artifact-16280532043.zip'
UART='github-actions-artifact-16361369047.zip'
BLOBS={'native_pipe_probe.py':'5c2ab20c942dc067ced3daddaf683db3c8877092','os_smoke.py':'6965ce3db8853c20f1269f882eb3d3929dd4462a','os_signal_restart.py':'2a03b5ce29e532c39458e94492590463a3c1565a'}
TAIL=b'R274 CONTROLLED DESCENDANT STDERR AFTER RESULT\n'
def sha(b): return hashlib.sha256(b).hexdigest()
def blob(b): return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def load(src,name,kind,ns):
    node=next(n for n in ast.parse(src).body if isinstance(n,kind) and n.name==name)
    exec(compile(ast.Module(body=[node],type_ignores=[]),name,'exec'),ns);return ns[name]
def child(fixture, case):
    d=Path(fixture).parent; j=json.loads(Path(fixture).read_text()); raw=bytes.fromhex(j['initial'])
    def emit(b):
        while b:
            n=os.write(1,b);b=b[n:]
    def stop(*_):
        signal.signal(signal.SIGTERM,signal.SIG_DFL);os.kill(os.getpid(),signal.SIGTERM)
    signal.signal(signal.SIGTERM,stop)
    if case=='inherited_regular_stderr':
        # Synchronize before parent emits UART; descendant holds only stderr of the streams.
        rd,wr=os.pipe();pid=os.fork()
        if pid==0:
            os.close(rd);os.close(0);os.close(1)
            os.write(wr,b'R');os.close(wr)
            deadline=time.monotonic()+5
            while not (d/'release').exists() and time.monotonic()<deadline:time.sleep(.005)
            if (d/'release').exists():
                n=os.write(2,TAIL);(d/'write-receipt.json').write_text(json.dumps({'bytes':n,'sha256':sha(TAIL[:n])}))
            os._exit(0)
        os.close(wr);assert os.read(rd,1)==b'R';os.close(rd);(d/'descendant.pid').write_text(str(pid))
    emit(raw)
    for cmd,chunk in j['commands']:
        read=b''
        while not read.endswith(b'\r'):
            b=os.read(0,1)
            if not b:raise RuntimeError('unexpected input EOF')
            read+=b
        if read!=cmd.encode()+b'\r':raise RuntimeError('command mismatch')
        emit(bytes.fromhex(chunk))
    while True:signal.pause()
def main(root,out):
    out.mkdir(exist_ok=False,parents=True)
    # Linux test-only subreaper: reap fixture-owned orphans, not a production change.
    libc=ctypes.CDLL(None,use_errno=True); assert libc.prctl(36,1,0,0,0)==0
    with zipfile.ZipFile(root/SRC) as z:
        assert z.testzip() is None; sources={n:z.read('python/tools/'+n) for n in BLOBS}
    assert {n:blob(b) for n,b in sources.items()}==BLOBS
    with zipfile.ZipFile(root/UART) as z:
        assert z.testzip() is None
        raw=z.read('r267/raw/scm/small_tail/captured.raw'); fixture=json.loads(z.read('r267/raw/scm/small_tail/fixture.json'))
        checks=json.loads(z.read('r267/raw/scm/small_tail/result.json'))['checks']
        historic=z.read('source.txt').decode().splitlines()
    assert bytes.fromhex(fixture['initial'])+b''.join(bytes.fromhex(c) for _,c in fixture['commands'])==raw
    results=[]
    for case in ('control','inherited_regular_stderr'):
        d=out/case;d.mkdir();f=d/'fixture.json';f.write_text(json.dumps(fixture));build=d/'build';build.mkdir();(build/'boot.bin').write_bytes(b'FIXTURE NOT AN IMAGE')
        pc=SimpleNamespace(require=require,sha=lambda p:sha(p.read_bytes()),read_json=lambda p:json.loads(p.read_text()),write_json=lambda p,o:p.write_text(json.dumps(o)+'\n'),executable=lambda x:x,env=lambda:dict(os.environ),qemu_identity=lambda x:{'fixture':True},prepare_native_lock=lambda _:None)
        pc.write_json(build/'build-manifest.json',dict(status='BUILT_NOT_RUN',artifacts={'boot.bin':pc.sha(build/'boot.bin')}))
        parser=load(sources['os_signal_restart.py'],'rights_snapshot',ast.FunctionDef,dict(re=re,pc=pc))
        Console=load(sources['os_smoke.py'],'Console',ast.ClassDef,dict(re=re,time=time,pc=pc,PROMPT=rb'cyxia:/> '))
        processes=[];lease_events=[]
        def popen(*a,**kw):
            # Isolate only the test-owned process group to guarantee teardown.
            p=subprocess.Popen(*a,**kw,start_new_session=True);processes.append(p);return p
        @contextlib.contextmanager
        def lease(*_):
            lease_events.append('enter')
            try:yield
            finally:lease_events.append('exit')
        env=dict(__file__='tools/native_pipe_probe.py',Path=Path,time=time,re=re,pc=pc,os=os,select=select,os_signal_restart=SimpleNamespace(rights_snapshot=parser),os_smoke=SimpleNamespace(PROMPT=rb'cyxia:/> ',Console=Console),os_x86=SimpleNamespace(producer_sources=lambda x:{'fixture':True},launch_argv=lambda *a,**k:[sys.executable,'-B',__file__,'--child',str(f),case]),native_lease=lease,DEFAULT_NATIVE_LOCK=None,idle_native_host=lambda:None,create_disk=lambda p:p,subprocess=SimpleNamespace(Popen=popen,PIPE=subprocess.PIPE,TimeoutExpired=subprocess.TimeoutExpired))
        env['PipeTransport']=load(sources['native_pipe_probe.py'],'PipeTransport',ast.ClassDef,env);env['PipeConsole']=load(sources['native_pipe_probe.py'],'PipeConsole',ast.ClassDef,env)
        run=load(sources['native_pipe_probe.py'],'stdio_run_probe',ast.FunctionDef,env); rdir=d/'run';desc=None
        try:
            rc=run(build,rdir,'scm-probe','SCM_PROBE',checks,verify_reclamation=True)
            rbytes=(rdir/'result.json').read_bytes();r=json.loads(rbytes);before=(rdir/'qemu-stderr.log').read_bytes();serial=(rdir/'serial.raw').read_bytes()
            (d/'stderr-at-return.raw').write_bytes(before);(d/'result-at-return.json').write_bytes(rbytes)
            assert rc==0 and r['status']=='PASS' and serial==raw and r['serial_sha256']==sha(raw) and lease_events==['enter','exit'],r
            assert len(processes)==1 and processes[0].returncode==-15
            if case=='inherited_regular_stderr':
                desc=int((d/'descendant.pid').read_text());os.kill(desc,0)
                # Confirm exact live descriptor, not just PID presence, at the helper return.
                target=os.readlink(f'/proc/{desc}/fd/2');assert Path(target).samefile(rdir/'qemu-stderr.log')
                (d/'descendant-fd2-at-return.txt').write_text(target+'\n')
                (d/'release').touch();end=time.monotonic()+2
                while not (d/'write-receipt.json').exists() and time.monotonic()<end:time.sleep(.005)
                assert (d/'write-receipt.json').exists()
                # Receipt may be observed before close; wait for test-owned descendant only.
                while time.monotonic()<end:
                    p,status=os.waitpid(desc,os.WNOHANG)
                    if p:break
                    time.sleep(.005)
                else:raise TimeoutError('descendant did not exit')
                desc=None
                receipt=json.loads((d/'write-receipt.json').read_text());assert receipt=={'bytes':len(TAIL),'sha256':sha(TAIL)}
            after=(rdir/'qemu-stderr.log').read_bytes();assert (rdir/'result.json').read_bytes()==rbytes
            assert after==before+(TAIL if case=='inherited_regular_stderr' else b'')
            (d/'stderr-after-return.raw').write_bytes(after)
            results.append(dict(case=case,helper_status=r['status'],helper_exit=rc,child_exit=r['qemu_exit_code'],lease_callback_events=lease_events,stderr_bytes_at_return=len(before),stderr_bytes_after_return=len(after),stderr_sha256_at_return=sha(before),stderr_sha256_after_return=sha(after),append_bytes=len(after)-len(before),result_json_unchanged=True,descendant_fd2_confirmed=case=='inherited_regular_stderr',serial_bytes=len(serial),serial_sha256=sha(serial)))
        finally:
            for p in processes:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                p.wait(timeout=1)
            if desc:
                end=time.monotonic()+1
                while time.monotonic()<end:
                    try:
                        if os.waitpid(desc,os.WNOHANG)[0]:break
                    except ChildProcessError:break
                    time.sleep(.005)
    print(json.dumps(dict(classification='AUXILIARY_HOST_CURRENT_HELPER_REGULAR_FILE_CUSTODY_NOT_QEMU',current_commit='9feb227e84c753ea39db4c03a7281b69288837a9',current_tree='758bbc700fe913e6c49f2cdd93e72592c895022b',source_blobs=BLOBS,historical_uart_identity=historic,input_sha256={n:sha((root/n).read_bytes()) for n in [SRC,UART]},python=sys.version,cases=results,limits='Historical real UART replay. Current helper functions extracted from archive; current blob identities separately read from remote. Real pipes, file stderr, child, inherited FD; fake image, QEMU identity, lease callback and disk; test-owned process group and subreaper only. No actual product/QEMU descendant or real lease behavior proven. PASS here is existing helper output, not a formal verdict.'),indent=2))
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--child':child(sys.argv[2],sys.argv[3])
    else:
        p=argparse.ArgumentParser();p.add_argument('--artifacts',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();main(a.artifacts,a.out)
