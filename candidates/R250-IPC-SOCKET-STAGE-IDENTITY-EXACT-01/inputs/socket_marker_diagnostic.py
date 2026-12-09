#!/usr/bin/env python3
"""Read-only auxiliary diagnostic against archived exact run_probe. No Guest execution."""
import ast, hashlib, json, pathlib, sys, tempfile, zipfile, platform
ROOT=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path('/mnt/data')
sha=lambda b:hashlib.sha256(b).hexdigest()
blob=lambda b:hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()

def archive(id, expected):
    p=ROOT/f'github-actions-artifact-{id}.zip'
    assert sha(p.read_bytes())==expected, str(p)
    z=zipfile.ZipFile(p); assert z.testzip() is None
    return z
with archive(16213804021,'4f60d4692abd2e8eaf8c61035934de1a4b452f5d5d300ce68cbb4cbfad505f2b') as z:
    runner=z.read('applied-os_signal_restart.py'); fixture=z.read('applied-test_os_signal_restart.py')
assert blob(runner)=='3beb7ae5cbd50bd8b433f7cd622e83f6cb5d6ee4'
assert blob(fixture)=='0114b11b761e53a89116324721d3a843d8ac81a7'
assert sha(runner)=='c0e9371c074bde074b26c4a0d952bf9077e88052f65f5d1da17b3ad9207bff4d'
# CHECKS is the actual tuple of tools/os_socket_rights_probe.py read at production HEAD
# 531181e1eae15bb516cb6cf35646daeb602aec76 (entry blob 273daf3eeb77cc749ead50e78c5bdde772aa4f53).
checks=('INFLIGHT','ROUNDTRIP','RELEASE','CREATOR_EXIT','SELF_CYCLE','CROSS_CYCLE','ROOTED_CYCLE','SHUTDOWN_CHAIN','TRUNCATION','CANCELLED_SEND')
with archive(16228168879,'53f2b120898953ae7d5df552f7f2e7a77ca4c2e2e291b4e8d09dba84b03458a1') as z:
    raw=z.read('ipc-cycle/guest/serial.raw'); result=json.loads(z.read('ipc-cycle/guest/result.json'))
    assert z.read('ipc-cycle/tested-tree.txt').strip()==b'6c71bbe1adc4003b044efccb2158dc6b358d95a6'
assert result['producers']['tools/os_signal_restart.py']==sha(runner)
assert result['checks']==list(checks)
start=b'SOCKET_RIGHTS_PROBE START\n'; end=b'SOCKET_RIGHTS_PROBE PASS\n'
rows=[('SOCKET_RIGHTS_PROBE '+c+' PASS\n').encode() for c in checks]
markers=lambda data:[s for s in data.splitlines() if s.startswith(b'SOCKET_RIGHTS_PROBE ')]
assert markers(raw)==[s.rstrip(b'\n') for s in [start,*rows,end]]
print(json.dumps({'python':platform.python_version(),'runner_sha256':sha(runner),'runner_blob':blob(runner),'harness_blob':blob(fixture),'historical_uart_sha256':sha(raw),'historical_stage_records':len(markers(raw)),'classification':'AUXILIARY_SYNTHETIC'}))
original=b'ELF pid=7 started;\nSOCKET_RIGHTS_PROBE SELF_CYCLE PASS\nSOCKET_RIGHTS_PROBE PASS\nUSER pid=7 Exited code=0\n'
# Expected results use the already existing R243 independent stage identity/order contract.
cases=[('exact',[start,*rows],True,b''),('missing',[start,*rows[1:]],False,b''),('suffix',[start,rows[0].replace(b'PASS\n',b'PASSING\n'),*rows[1:]],False,b''),('duplicate',[start,rows[0],*rows],False,b''),('reordered',[start,rows[1],rows[0],*rows[2:]],False,b''),('prefix',[start,b'NOT_'+rows[0],*rows[1:]],False,b''),('missing_start',rows,False,b''),('late_duplicate',[start,*rows],False,rows[0])]
class Mutate(ast.NodeTransformer):
    def __init__(self,payload,late): self.payload=payload;self.late=late;self.n=0;self.m=0;self.k=0
    def visit_Constant(self,node):
        if node.value==original:
            self.n+=1;return ast.copy_location(ast.Constant(self.payload),node)
        if self.late and node.value==b'SOCKET_RIGHTS_PROBE FAILURE_ATOMICITY':
            self.k+=1;return ast.copy_location(ast.Constant(self.late),node)
        return node
    def visit_Tuple(self,node):
        if len(node.elts)==1 and isinstance(node.elts[0],ast.Constant) and node.elts[0].value=='SELF_CYCLE':
            self.m+=1;return ast.copy_location(ast.Tuple(elts=[ast.Constant(c) for c in checks],ctx=ast.Load()),node)
        return self.generic_visit(node)
failed=0
with tempfile.TemporaryDirectory() as tmp:
    path=pathlib.Path(tmp)/'os_signal_restart.py';path.write_bytes(runner)
    for name,lines,expected,late in cases:
        payload=b'ELF pid=7 started;\n'+b''.join(lines)+end+b'USER pid=7 Exited code=0\n'
        t=Mutate(payload,late); tree=t.visit(ast.parse(fixture));assert (t.n,t.m,t.k)==(1,1,int(bool(late)))
        env={'__file__':str(path.with_name('test_os_signal_restart.py')),'__name__':'synthetic_harness'}
        exec(compile(ast.fix_missing_locations(tree),'candidate-test-harness','exec'),env)
        rc,res,observed,actual=env['TerminalTests']().exercise('post_quit_failure_atomicity' if late else 'clean')
        assert observed==payload+late and actual==0 and res['serial_sha256']==sha(observed)
        accepted=rc==0 and res['status']=='PASS'; passed=accepted==expected;failed+=not passed
        print(json.dumps(dict(case=name,expected='accept' if expected else 'reject',actual=res['status'],rc=rc,assertion='PASS' if passed else 'FAIL',serial_eof=res.get('serial_eof'),raw=observed.decode(),serial_sha256=sha(observed))))
print(f'assertion_mismatches={failed}/{len(cases)}')
raise SystemExit(bool(failed))
