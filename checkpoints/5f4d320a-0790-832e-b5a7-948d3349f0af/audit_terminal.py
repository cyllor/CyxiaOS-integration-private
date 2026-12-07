#!/usr/bin/env python3
"""Independent host diagnostic on immutable R202 UARTs, not a QEMU run.
The old predicate is the candidate's wait_for substring test. The strict
predicate is a proposed diagnostic, not the production verifier or a frozen ABI.
"""
import hashlib, json, re, zipfile
from pathlib import Path
ROOT=Path('/mnt/data')
ARCHIVES={
 'pr': ('R202-reference.zip','fe4281d83ad3de85567264c30c2c8a1530797502fe61dcf3c7a044d03b2ca345'),
 'push': ('R202-push-reference.zip','a03fae143e6f70849eabb57b8c8062385525fe29669b0de527375243c5e15aa6'),
}
END=b'AI_SYSTEM_END'
POSIX=b'POSIX EL0 C program: PASS'
SERVER=b'NATIVE_IPC_SERVER_PASS'
CLIENT=b'NATIVE_IPC_CLIENT_PASS'
EXIT=re.compile(rb'USER pid=(\d+) Exited code=(-?\d+) free_pages=\d+ fault=0x[0-9a-fA-F]+ far=0x[0-9a-fA-F]+')
def sha(b):return hashlib.sha256(b).hexdigest()
def old(raw,cpus):
    markers=[POSIX,b'USER pid=1 Exited code=0 ',f'AI_SYSTEM schema=1 architecture=x86_64 cpus={cpus} '.encode(),END]
    if cpus>1:markers.extend([SERVER,CLIENT,b'USER pid=2 Exited code=0 ',b'USER pid=3 Exited code=0 '])
    return all(m in raw for m in markers)
def strict(raw,cpus):
    # Only complete LF-delimited lines, tolerate one preceding CR.
    lines=[x.removesuffix(b'\r') for x in raw.split(b'\n')[:-1]]
    expected=[POSIX,END]+([SERVER,CLIENT] if cpus>1 else [])
    if any(lines.count(x)!=1 for x in expected):return False
    head=f'AI_SYSTEM schema=1 architecture=x86_64 cpus={cpus} '.encode()
    if sum(x.startswith(head) for x in lines)!=1:return False
    exits={}
    for x in lines:
        if x.startswith(b'USER pid=') and b' Exited ' in x:
            match=EXIT.fullmatch(x)
            if not match:return False
            pid,code=map(int,match.groups())
            if pid in exits:return False
            exits[pid]=code
    return exits==({1:0,2:0,3:0} if cpus>1 else {1:0})
def main():
    records=[]; cases=[]; windows=[]
    for kind,(name,digest) in ARCHIVES.items():
        p=ROOT/name; assert sha(p.read_bytes())==digest, name
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None
            for scenario in ('1','2','4','cold-reboot','corrupt-reboot'):
                prefix=f'x86-candidate-on/run/{scenario}/'
                raw=z.read(prefix+'uart.log'); err=z.read(prefix+'qemu-stderr.log')
                rec=dict(archive=kind,scenario=scenario,uart_bytes=len(raw),uart_sha256=sha(raw),last_bytes=raw[-32:].hex(),lf_terminated=raw.endswith(b'\n'),stderr_sha256=sha(err),stderr_signal_15=b'signal 15' in err)
                if scenario.isdigit():
                    cpus=int(scenario); i=raw.index(END); j=raw.find(b'\n',i)
                    rec.update(old_predicate=old(raw,cpus),strict_predicate=strict(raw,cpus),end_line_complete=j!=-1)
                    # Synthetically finish the historical terminal line if capture stopped early.
                    # Never label this generated LF as a recovered real byte.
                    complete=raw[:j+1] if j!=-1 else raw[:i+len(END)]+b'\r\n'
                    assert old(complete,cpus) and strict(complete,cpus)
                    for stop in range(i, i+len(END)+3):
                        frag=complete[:stop]; windows.append(dict(archive=kind,cpus=cpus,offset_from_end_start=stop-i,old=old(frag,cpus),strict=strict(frag,cpus)))
                    edits=[('valid',complete,True),('negated_posix',complete.replace(POSIX,b'NOT '+POSIX,1),False),('negated_exit',complete.replace(b'USER pid=1 Exited',b'NOT USER pid=1 Exited',1),False),('duplicate_exit',complete.replace(END,b'USER pid=1 Exited code=9 free_pages=64 fault=0x0 far=0x0\r\n'+END,1),False),('end_suffix',complete.replace(END,END+b'_INVALID',1),False),('end_unterminated',complete[:i+len(END)],False)]
                    if cpus>1:edits += [('negated_server',complete.replace(SERVER,b'NOT '+SERVER,1),False),('negated_client',complete.replace(CLIENT,b'NOT '+CLIENT,1),False)]
                    for label,data,expected in edits:
                        a,b=old(data,cpus),strict(data,cpus)
                        assert b==expected,(kind,scenario,label)
                        cases.append(dict(archive=kind,cpus=cpus,case=label,expected=expected,old=a,strict=b,old_correct=a==expected,strict_correct=b==expected))
                records.append(rec)
    result=dict(scope='historical raw archive audit and synthetic host predicate diagnostics only',records=records,cases=cases,fragment_windows=windows,summary=dict(records=len(records),end_missing=sum(not r['end_line_complete'] for r in records if 'end_line_complete'in r),cases=len(cases),old_correct=sum(c['old_correct'] for c in cases),strict_correct=sum(c['strict_correct'] for c in cases),fragment_cases=len(windows),old_early=sum(c['old'] and not c['strict'] for c in windows)))
    print(json.dumps(result['summary'],indent=2));Path(__file__).with_name('audit_terminal.json').write_text(json.dumps(result,indent=2)+'\n')
    for r in records:print(r['archive'],r['scenario'],r['uart_bytes'],'LF-end',r['lf_terminated'],'report-end-line',r.get('end_line_complete'),'stderr-signal-15',r['stderr_signal_15'])
if __name__=='__main__':main()
