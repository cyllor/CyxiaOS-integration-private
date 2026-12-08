#!/usr/bin/env python3
"""Isolated AUXILIARY replay of exact run_probe; all peripheral IO is synthetic."""
import argparse
import ast
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

EXPECTED_BLOB = 'd91ff74b6b5afce060acf809be2bd374f40ca557'

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def replay(source, scenario, root):
    class Process:
        returncode = None
        def poll(self): return self.returncode
        def wait(self, timeout):
            if scenario == 'shutdown_timeout' and self.returncode is None: raise TimeoutError('synthetic timeout')
            return self.returncode
        def terminate(self): self.returncode = -15
        def kill(self): self.returncode = -9
    proc = Process()
    class Console:
        def __init__(self, sock, process, capture_path):
            self.raw = bytearray(); self.commands = []; self.capture_path = capture_path
            self.capture_path.write_bytes(b''); self.drained = False
        def append(self, raw):
            self.raw.extend(raw)
            with self.capture_path.open('ab') as f: f.write(raw)
        def command(self, command):
            at = len(self.raw); self.commands.append({'command':command,'serial_offset':at})
            self.append(b'ELF pid=7 started;\nSOCKET_RIGHTS_PROBE SELF_CYCLE PASS\nSOCKET_RIGHTS_PROBE PASS\nUSER pid=7 Exited code=0\n')
            return at
        def until(self, pattern, start=0, timeout=30):
            if pattern == b'PROMPT': return re.search(b'PROMPT', b'PROMPT')
            if scenario == 'early_failure' and b'Exited' in pattern: raise ValueError('guest failure')
            match = re.search(pattern, self.raw[start:], re.MULTILINE)
            if not match: raise TimeoutError(repr(pattern))
            return match
        def pump(self, *, require_running=True):
            if not self.drained:
                self.drained = True
                if scenario == 'late_failure': self.append(b'SOCKET_RIGHTS_PROBE FAIL: late failure\n')
                if scenario == 'late_io_error': raise OSError('synthetic final serial I/O error')
                if scenario == 'spontaneous_nonzero': proc.returncode = 7
            # Same failure class as Console.pump for a late probe failure token.
            if re.search(rb'_PROBE (?:RESULT )?FAIL[\s:]', self.raw): raise ValueError('guest failure')
    class Qmp:
        def __init__(self, sock): pass
        def receive(self, deadline): pass
        def execute(self, cmd):
            if cmd == 'quit' and scenario != 'shutdown_timeout':
                proc.returncode = 7 if scenario == 'shutdown_nonzero' else 0
    def write_json(path, obj): path.write_text(json.dumps(obj, indent=2)+'\n')
    def snapshot(console):
        # Synthetic positive control; not evidence of product resource counters.
        n = len(console.commands)
        return {'objects':{'capacity':128,'live':0},'domains':{
            k:dict(granted=n,released=n,grant_units=n,release_units=n,cancelled=0)
            for k in ('ancillary_messages','ancillary_references')}}
    env = dict(__file__=str(source), Path=Path, json=json,
        pc=SimpleNamespace(require=require,sha=digest,read_json=lambda p:json.loads(p.read_text()),
                           write_json=write_json,executable=lambda x:x,env=lambda:{}),
        os_x86=SimpleNamespace(producer_sources=lambda x:{'synthetic':True}, launch_argv=lambda *a,**k:['qemu','-serial','dummy']),
        os_smoke=SimpleNamespace(Console=Console,connect=lambda *a:None,PROMPT=b'PROMPT'),
        Qmp=Qmp, subprocess=SimpleNamespace(Popen=lambda *a,**k:proc,DEVNULL=-3,TimeoutExpired=TimeoutError),
        time=SimpleNamespace(monotonic=lambda:0.,sleep=lambda x:None),tempfile=tempfile,
        native_lease=lambda *a:contextlib.nullcontext(), DEFAULT_NATIVE_LOCK=None,idle_native_host=lambda:None,
        create_disk=lambda p:p,rights_snapshot=snapshot)
    tree=ast.parse(source.read_bytes(),filename=str(source))
    node=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='run_probe')
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),'exec'),env)
    build=root/'build'; build.mkdir(); (build/'boot.bin').write_bytes(b'SYNTHETIC NOT AN IMAGE')
    write_json(build/'build-manifest.json',{'status':'BUILT_NOT_RUN','artifacts':{'boot.bin':digest(build/'boot.bin')}})
    output=root/'run'
    with contextlib.redirect_stdout(io.StringIO()):
        rc=env['run_probe'](build,output,'socket-rights-probe','SOCKET_RIGHTS_PROBE',('SELF_CYCLE',),verify_reclamation=True)
    result=json.loads((output/'result.json').read_text())
    return {'scenario':scenario,'expected_exit':0 if scenario=='clean' else 1,'actual_exit':rc,
            'reported_status':result['status'],'reported_qemu_exit':result.get('qemu_exit_code'),
            'synthetic_process_exit':proc.returncode,'serial_late_fail':b'_PROBE FAIL:' in (output/'serial.raw').read_bytes(),
            'reclamation_status':result.get('reclamation',{}).get('status'),'error':result.get('error'),
            'shutdown_error':result.get('shutdown_error')}

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('source',type=Path); parser.add_argument('--output',type=Path)
    args=parser.parse_args(); raw=args.source.read_bytes(); blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    require(blob==EXPECTED_BLOB,'source blob mismatch')
    print('source_blob='+blob+' sha256='+hashlib.sha256(raw).hexdigest())
    scenarios=('clean','early_failure','late_failure','late_io_error','spontaneous_nonzero','shutdown_nonzero','shutdown_timeout')
    with tempfile.TemporaryDirectory(prefix='ipc-terminal-fixture-') as tmp:
        rows=[]
        for s in scenarios:
            root=Path(tmp)/s; root.mkdir(); row=replay(args.source,s,root); rows.append(row); print(json.dumps(row,sort_keys=True))
    mismatch=sum(x['actual_exit']!=x['expected_exit'] for x in rows)
    print(f'assertion_mismatches={mismatch}/{len(rows)}')
    if args.output: args.output.write_text(json.dumps(rows,indent=2)+'\n')
    return int(mismatch!=0)
if __name__=='__main__': raise SystemExit(main())
