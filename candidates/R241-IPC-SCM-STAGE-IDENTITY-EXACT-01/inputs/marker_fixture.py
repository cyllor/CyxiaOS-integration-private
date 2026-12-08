"""Read-only candidate diagnostic. Synthetic serial/test harness; never a Guest run."""
import ast, hashlib, json, pathlib, tempfile, sys
from types import SimpleNamespace
ROOT=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path('/mnt/data/r235ipc')
runner=(ROOT/'applied-os_signal_restart.py').read_bytes()
fixture=(ROOT/'applied-test_os_signal_restart.py').read_bytes()
assert hashlib.sha256(runner).hexdigest()=='89f427d8ffa9c9b7f612a0442c6ad842f1bced745840945cabf14fc88f69c3ac'
assert hashlib.sha256(fixture).hexdigest()=='a9388383c83cbee6b0f6764ebccd23c4a017eebfd3a8b7b8f165da358fa00493'
# Actual SCM entry's CHECKS list, read from current production tools/os_scm_probe.py.
checks=('CREATOR_EXIT','INFLIGHT_IDENTITY','STREAM_BOUNDARY','FAILURE_ATOMICITY','CONTROL_TRUNCATION','FD_CAPACITY','QUEUE_BACKPRESSURE','SHORT_WRITE','BLOCKING_SEND_BOUNDARY','UNRECEIVED_RELEASE')
rows=[('SCM_PROBE '+c+' PASS\n').encode() for c in checks]
original=b'ELF pid=7 started;\nSOCKET_RIGHTS_PROBE SELF_CYCLE PASS\nSOCKET_RIGHTS_PROBE PASS\nUSER pid=7 Exited code=0\n'
cases=[('exact',rows,True),('missing',rows[1:],False),('suffix', [rows[0].replace(b'PASS\n',b'PASSING\n')]+rows[1:],False),('duplicate',rows[:1]+rows,False),('reordered',[rows[1],rows[0]]+rows[2:],False),('prefix',[b'NOT_'+rows[0]]+rows[1:],False)]
class Mutate(ast.NodeTransformer):
    def __init__(self,payload): self.payload=payload;self.input_changes=0;self.check_changes=0
    def visit_Constant(self,node):
        if node.value==original:
            self.input_changes+=1;return ast.copy_location(ast.Constant(self.payload),node)
        if node.value=='SOCKET_RIGHTS_PROBE':return ast.copy_location(ast.Constant('SCM_PROBE'),node)
        return node
    def visit_Tuple(self,node):
        if len(node.elts)==1 and isinstance(node.elts[0],ast.Constant) and node.elts[0].value=='SELF_CYCLE':
            self.check_changes+=1;return ast.copy_location(ast.Tuple(elts=[ast.Constant(c) for c in checks],ctx=ast.Load()),node)
        return self.generic_visit(node)
failed=0
with tempfile.TemporaryDirectory() as tmp:
    path=pathlib.Path(tmp)/'os_signal_restart.py';path.write_bytes(runner)
    for name,lines,expected in cases:
        payload=b'ELF pid=7 started;\n'+b''.join(lines)+b'SCM_PROBE PASS\nUSER pid=7 Exited code=0\n'
        t=Mutate(payload); tree=t.visit(ast.parse(fixture));assert (t.input_changes,t.check_changes)==(1,1)
        env={'__file__':str(path.with_name('test_os_signal_restart.py')),'__name__':'synthetic_harness'}
        exec(compile(ast.fix_missing_locations(tree),'candidate-test-harness','exec'),env)
        rc,result,raw,actual=env['TerminalTests']().exercise('clean')
        assert raw==payload and actual==0
        accepted=rc==0 and result['status']=='PASS'
        passed=accepted==expected;failed+=not passed
        print(json.dumps(dict(case=name,expected='accept' if expected else 'reject',actual=result['status'],rc=rc,assertion='PASS' if passed else 'FAIL',raw=raw.decode(),serial_sha256=result['serial_sha256']),ensure_ascii=False))
print(f'assertion_mismatches={failed}/{len(cases)}')
raise SystemExit(bool(failed))
