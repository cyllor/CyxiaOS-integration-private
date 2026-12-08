"""R234 diagnostic on exact full-source checkout; no production edits or Guest.
Finite synthetic socket and clock, actual temporary capture writes. Diagnostic
thresholds only; no new approved product threshold or acceptance verdict.
"""
import ast
import hashlib, json, re, sys, tempfile
from pathlib import Path
from types import SimpleNamespace

LIMIT = 4 * 1024 * 1024

def bind(path, expected_blob, node_type, name):
    raw = path.read_bytes()
    blob = hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()
    if blob != expected_blob:
        raise SystemExit(f'SOURCE_MISMATCH {path}: {blob}')
    nodes = [n for n in ast.parse(raw).body if isinstance(n, node_type) and n.name == name]
    if len(nodes) != 1:
        raise SystemExit(f'SOURCE_MISMATCH {path}: {name}')
    print(json.dumps({'path': str(path), 'git_blob': blob, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}))
    return compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec')

class Clock:
    def __init__(self): self.t = 0
    def monotonic(self): return self.t
    def sleep(self, dt): self.t += dt

class FiniteSocket:
    def __init__(self, chunks, clock, dt=0):
        self.chunks = iter(chunks)
        self.clock = clock
        self.dt = dt
        self.calls = 0
    def setblocking(self, enabled): assert not enabled
    def recv(self, n):
        self.calls += 1
        try: data = next(self.chunks)
        except StopIteration: raise BlockingIOError()
        assert len(data) <= n
        self.clock.t += self.dt
        return data

def run_case(name, chunks, dt, kind, expected):
    clock = Clock()
    scope = {'pc':SimpleNamespace(require=require),'re':re,'time':clock}
    exec(source, scope)
    sock = FiniteSocket(chunks, clock, dt)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp)/'serial.raw'
        c = scope['Console'](sock, SimpleNamespace(poll=lambda:None), raw)
        try:
            if kind == 'pump': c.pump(require_running=False)
            else: c.until(rb'READY\n', timeout=1)
            outcome = 'ACCEPT'
        except (ValueError, TimeoutError) as e:
            outcome = type(e).__name__
        saved = raw.stat().st_size
        obs = {'case':name,'outcome':outcome,'capture_bytes':saved,'buffer_bytes':len(c.raw),
               'recv_calls':sock.calls,'synthetic_clock_s':round(clock.t,4)}
        if kind == 'pump': actual = outcome == expected and saved <= LIMIT and len(c.raw)<=LIMIT
        else: actual = outcome == expected
        obs['expected_outcome']=expected
        if kind=='pump': obs['expected_max_capture_bytes']=LIMIT
        if kind=='until': obs['deadline_s']=1
        obs['assertion']='PASS' if actual else 'FAIL'
        return obs

root = Path(sys.argv[1])
source = bind(root/'tools/os_smoke.py', '6965ce3db8853c20f1269f882eb3d3929dd4462a', ast.ClassDef, 'Console')
pc_scope = {}
exec(bind(root/'tools/x86_64.py', '4225b0d6f5d86fdd39aa4a9e2535ebd766c6b770', ast.FunctionDef, 'require'), pc_scope)
require = pc_scope['require']
print(json.dumps({'python':sys.version.split()[0]},sort_keys=True))
results=[
    run_case('small_capture_positive',[b'ok\n'],0,'pump','ACCEPT'),
    run_case('finite_5MiB_continuous_capture',[b'x'*65536]*80,0,'pump','ValueError'),
    run_case('ready_before_deadline',[b'READY\n'],0.25,'until','ACCEPT'),
    run_case('ready_after_deadline',[b'REA',b'DY\n'],0.6,'until','TimeoutError'),
    run_case('no_ready_after_deadline',[b'other\n'],1.2,'until','TimeoutError'),
]
for obs in results: print(json.dumps(obs,sort_keys=True))
failures=sum(r['assertion']=='FAIL' for r in results)
print(f'assertion_mismatches={failures}/{len(results)}')
raise SystemExit(bool(failures))
