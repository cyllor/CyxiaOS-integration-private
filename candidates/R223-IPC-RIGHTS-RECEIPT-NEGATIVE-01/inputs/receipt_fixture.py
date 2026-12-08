import ast, hashlib, re, sys
from pathlib import Path
from types import SimpleNamespace

source = Path(sys.argv[1]).read_bytes()
if '--excerpt' not in sys.argv:
    blob = hashlib.sha1(b'blob '+str(len(source)).encode()+b'\0'+source).hexdigest()
    assert blob == 'd91ff74b6b5afce060acf809be2bd374f40ca557', blob
node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'rights_snapshot')
class Rejected(Exception): pass
def require(condition, reason):
    if not condition: raise Rejected(reason)
ns = {'re': re, 'pc': SimpleNamespace(require=require)}
exec(compile(ast.Module(body=[node], type_ignores=[]), '<rights_snapshot>', 'exec'), ns)
class Console:
    def __init__(self, raw): self.raw = raw
    def command(self, cmd):
        assert cmd == 'ai system'
        return 0
    def until(self, pattern, at):
        assert re.search(pattern, self.raw[at:])
objects = b'OFD_OBJECTS live=0 references=0 capacity=128 epolls=0 watches=0 fd_refs=0 staged_refs=0 inflight_refs=0 staged_messages=0 inflight_messages=0\n'
domain = b' granted=1 released=1 grant_units=1 release_units=1 cancelled=0\n'
rest = b'AI_DOMAIN name=ancillary_messages'+domain+b'AI_DOMAIN name=ancillary_references'+domain+b'AI_SYSTEM_END\n'
cases = [('valid', objects, True), ('conflicting_duplicate', objects.replace(b'live=0',b'live=1 live=0'),False), ('equal_duplicate', objects.replace(b'live=0',b'live=0 live=0'),False), ('numeric_suffix',objects.replace(b'live=0',b'live=0junk'),False), ('embedded_key',objects.replace(b'live=0',b'not-live=0'),False), ('missing',objects.replace(b'live=0 ',b''),False), ('duplicate_row',objects+objects,False), ('negative',objects.replace(b'live=0',b'live=-1'),False)]
failures = 0
for name, row, expected in cases:
    try:
        value = ns['rights_snapshot'](Console(row+rest))
        accepted = True
        assert value['objects']['live'] == 0
    except Rejected:
        accepted = False
    ok = accepted == expected
    failures += not ok
    print(f'{name}: expected={expected} observed={accepted} {"OK" if ok else "MISMATCH"}')
print(f'assertion_mismatches={failures}/{len(cases)}')
sys.exit(int(failures != 0))
