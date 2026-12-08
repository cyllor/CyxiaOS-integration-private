#!/usr/bin/env python3
"""Synthetic guard unit cases only: no Guest and no product acceptance."""
import hashlib, json, pathlib, subprocess, sys, tempfile
P=pathlib.Path(__file__).with_name('check_terminal_guard.py')
off=b'CYXIA_CONTROL_PLANE enabled=false attachment=absent'
fault=b'USER pid=2 Fault code=139 free_pages=56 fault=0x4 far=0xffff800000100000'
kill=b'USER pid=1 killed; pages reclaimed'
end=b'USER pid=3 Exited code=0 free_pages=64 fault=0x0 far=0x0'
base=[off,b'NATIVE_SERVICE_ALIVE private-memory=PASS',b'USER_FAULT vector=14 error=0x4 address=0xffff800000100000 instruction=0x1234',fault,kill,b'POSIX EL0 C program: PASS',end,b'hello from EL0']
cases=[('valid',base,b'cyxia:/> ',True),('valid_partial_prompt',base,b'cyx',True),('valid_no_prompt',base,b'',True),('valid_info',base+[b'USER pid=1 state=Running'],b'cyxia:/> ',True),('malformed_duplicate',base+[fault.replace(b'Fault code=',b'Fault  code=')],b'cyxia:/> ',False),('extra_kill',base+[b'USER pid=4 killed; pages reclaimed'],b'cyxia:/> ',False),('contradictory_control',base+[off.replace(b'false',b'true')],b'cyxia:/> ',False),('duplicate_control',base+[off],b'cyxia:/> ',False),('missing_control',base[1:],b'cyxia:/> ',False),('duplicate_terminal',base+[fault],b'cyxia:/> ',False),('missing_terminal',[x for x in base if x!=kill],b'cyxia:/> ',False),('wrong_order',[off,kill,fault,end],b'cyxia:/> ',False),('truncated_terminal_tail',base,b'USER pid=4 killed;',False),('leading_space_extra',base+[b' '+kill],b'cyxia:/> ',False),('wrong_exit_fault',base[:-2]+[end.replace(b'fault=0x0',b'fault=0x4'),base[-1]],b'cyxia:/> ',False)]
rows=[]
with tempfile.TemporaryDirectory() as td:
    for name,lines,tail,want in cases:
        raw=b'\r\n'.join(lines)+b'\r\n'+tail
        f=pathlib.Path(td)/'uart';f.write_bytes(raw);sha=hashlib.sha256(raw).hexdigest()
        r=subprocess.run([sys.executable,'-B',str(P),str(f),sha],capture_output=True,text=True,timeout=5)
        v=json.loads(r.stdout); rows.append(dict(case=name,expected='ACCEPT' if want else 'REJECT',observed=v['outcome'],exit_code=r.returncode,reason=v['reason'],sha256=sha,matched=(v['outcome']=='ACCEPT')==want and r.returncode==int(not want)))
    r=subprocess.run([sys.executable,'-B',str(P),str(f),'0'*64],capture_output=True,text=True,timeout=5)
    v=json.loads(r.stdout);rows.append(dict(case='digest_mismatch',expected='REJECT',observed=v['outcome'],exit_code=r.returncode,reason=v['reason'],matched=v['outcome']=='REJECT' and r.returncode==1))
print(json.dumps(dict(kind='SYNTHETIC_AUXILIARY_UNIT_TEST',formal_verdict=False,new_guest=False,cases=rows,matched=sum(x['matched'] for x in rows),total=len(rows)),indent=2))
sys.exit(int(not all(x['matched'] for x in rows)))
