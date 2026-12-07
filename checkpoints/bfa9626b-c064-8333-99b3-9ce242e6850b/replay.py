"""Narrow host diagnostic, not a QEMU or formal acceptance run.
Usage: python replay.py source.py /path/to/R194-reference-failure.zip output.json
source.py can be exact complete verifier or the included excerpts.
"""
import ast,copy,hashlib,json,re,sys,zipfile
from pathlib import Path

def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)

def fnv(data):
    h=2166136261
    for b in data: h=((h^b)*16777619)&0xffffffff
    return f'{h:08x}'

src,archive,out=map(Path,sys.argv[1:]); raw=src.read_text(); tree=ast.parse(raw)
ns={'re':re,'require':require}
names=('stopped_cpus','read_mmio32','validate_device_registers')
parts={n.name:ast.get_source_segment(raw,n)+'\n' for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names}
assert set(parts)==set(names)
print('function identities',json.dumps({k:{'bytes':len(v.encode()),'fnv1a':fnv(v.encode()),'sha256':hashlib.sha256(v.encode()).hexdigest()} for k,v in parts.items()}))
exec(compile('\n'.join(parts[n] for n in names),str(src),'exec'),ns)
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='92d76da17767a66e89a8e513b177825259559f37980d228a22b2b84f2ea4b583'
class Qmp:
    def __init__(self,reply): self.reply=reply
    def execute(self,name,args):
        assert name=='human-monitor-command'
        return self.reply(args['command-line'])
results=[]
def check(path,kind,expected,call):
    try: call(); actual='ACCEPT'; error=None
    except ValueError as e: actual='REJECT'; error=str(e)
    results.append(dict(path=path,case=kind,expected=expected,actual=actual,error=error,ok=actual==expected))

def regtext(rows):
    return '\n'.join(f'CPU#{i}\nPC={int(r["pc"],16):016x} PSTATE={int(r["pstate"],16):08x}' for i,r in rows)

with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for path in sorted(n for n in z.namelist() if n.endswith('terminal/summary.json')):
        d=json.loads(z.read(path));
        if d['status']!='PASS': continue
        for key in ('terminal_registers_first','terminal_registers_second'):
            rows=list(d[key].items()); cpus=d['vcpu_count']; pcs=[int(r['pc'],16) for _,r in rows]
            # Construct a park interval consistent with the retained PC values;
            # this is not an independent ELF-symbol proof.
            park={'va':min(pcs)-4}; assert max(pcs)<=park['va']+8
            def reg(rs): return ns['stopped_cpus'](Qmp(lambda _:regtext(rs)),park,cpus)
            p=path+':'+key
            check(p,'unique','ACCEPT',lambda:reg(rows))
            check(p,'reversed unique','ACCEPT',lambda:reg(rows[::-1]))
            for i,r in rows:
                check(p,'duplicate '+i,'REJECT',lambda:reg(rows+[(i,r)]))
                check(p,'duplicate numeric alias '+i,'REJECT',lambda:reg(rows+[('0'+i,r)]))
            check(p,'missing last','REJECT',lambda:reg(rows[:-1]))
            bad=copy.deepcopy(rows); bad[0][1]['pstate']='0x0'
            check(p,'invalid pstate','REJECT',lambda:reg(bad))
        devices=d['dma']['devices']
        vals={r['mmio_pa']+o:r[k] for r in devices for o,k in ((8,'device_id'),(0x70,'device_status'),(0x44,'last_selected_queue_ready'))}
        def mmio(badaddr=None, delta=0x1000, badval=None, malformed=False):
            def reply(cmd):
                a=int(cmd.split()[-1],16); v=vals[a]
                if a==badaddr: a+=delta
                if badval is not None and a==badval: v^=1
                return 'bad response' if malformed else f'{a:016x}: 0x{v:08x}\n'
            return ns['validate_device_registers'](Qmp(reply),d,copy.deepcopy(devices))
        if vals:
            check(path,'correct MMIO','ACCEPT',mmio)
            for a in vals: check(path,f'wrong address {a:#x}','REJECT',lambda:mmio(a))
            check(path,'wrong device ID','REJECT',lambda:mmio(badval=devices[0]['mmio_pa']+8))
            check(path,'malformed reply','REJECT',lambda:mmio(malformed=True))
counts={}
for r in results:
    k=r['case'].split(' ')[0];v=counts.setdefault(k,[0,0]);v[0]+=1;v[1]+=r['ok']
report={'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'total':len(results),'passed':sum(r['ok'] for r in results),'groups':counts,'results':results}
out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='results'},indent=2));sys.exit(int(report['passed']!=report['total']))
