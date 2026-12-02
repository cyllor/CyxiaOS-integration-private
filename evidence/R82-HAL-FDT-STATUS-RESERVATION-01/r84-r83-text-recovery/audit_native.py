#!/usr/bin/env python3
"""Recompute archived native fixture evidence; no guest execution, no acceptance upgrade."""
from pathlib import Path
import csv, hashlib, json, re, struct, subprocess, sys
root=Path(__file__).resolve().parent.parent;ev=root/'ev';source=root/'source/CyxiaOS';prev=root/'previous'
sys.path.insert(0,str(source/'tools'));sys.path.insert(0,str(ev))
from verify_smp import validate, boot_ram_mib
from transport import FrameDecoder
from mutate_fdt import inspect
sha=lambda b:hashlib.sha256(b).hexdigest()
new_tree=(ev/'candidate-tree.txt').read_text().strip();old_handoff=json.loads((prev/'handoff.json').read_text()); old_tree=old_handoff['candidate_tree'];
qemu_hash={q:sha((root/'downloads'/i/'qemu-system-aarch64').read_bytes()) for q,i in [('stock','15580363517'),('patched','15580548206')]}

def unwind(elf):
 data=subprocess.check_output(['readelf','-Ws',str(elf)],text=True); l=next(l.split() for l in data.splitlines() if re.search(r'rust_begin_unwind$',l));start=int(l[1],16);return start,start+int(l[2])

def audit(d,elf,tree,ram,positive,run_name,kind):
 j=json.loads((d/'summary.json').read_text());raw_elf=elf.read_bytes();assert j.get('qemu_exit')==0 and 'error' not in j and j['mutation_verified'];assert j['elf_sha256']==sha(raw_elf) and j['verifier_source_tree']==tree;assert j['ram_mib']==boot_ram_mib(raw_elf)==ram
 if kind=='new':assert j['qemu_sha256']==qemu_hash[run_name.split('-')[1]]
 argv=j['argv'];assert argv[argv.index('-m')+1]==f'{ram}M' and argv[argv.index('-smp')+1]=='4' and argv[argv.index('-cpu')+1]=='cortex-a53' and argv[argv.index('-global')+1]=='virtio-mmio.force-legacy=false';assert argv[argv.index('-machine')+1]=='virt-10.2,gic-version=2,secure=off,virtualization=off'
 q=json.loads((d/'qmp.json').read_text());assert 'QMP' in q[0]['recv']; pending=None;ids=set();cmds=[];states=[];events=[];dumps=[];cpus=None
 for z in q[1:]:
  if 'send'in z:
   assert pending is None;pending=z['send'];assert pending['id'] not in ids;ids.add(pending['id']);cmds.append(pending['execute'])
  else:
   v=z['recv'];assert pending is not None
   if 'event'in v:
    expected={'cont':'RESUME','stop':'STOP','quit':'SHUTDOWN'};assert expected[pending['execute']]==v['event'];events.append(v)
   else:
    assert v['id']==pending['id'] and 'return' in v and 'error' not in v
    if pending['execute']=='query-status':states.append(v['return'])
    if pending['execute']=='query-cpus-fast':cpus=v['return']
    if pending['execute']=='pmemsave':dumps.append(pending['arguments'])
    pending=None
 assert pending is None and len(ids)==12 and len(events)==3
 assert cmds==['qmp_capabilities','query-status','pmemsave','pmemsave','pmemsave','cont','stop','query-status','query-cpus-fast','pmemsave','pmemsave','quit']
 assert states==[{'status':'prelaunch','running':False},{'status':'paused','running':False}];assert [v['event'] for v in events]==['RESUME','STOP','SHUTDOWN'];assert events[-1]['data']=={'guest':False,'reason':'host-qmp-quit'};times=[(v['timestamp']['seconds'],v['timestamp']['microseconds']) for v in events];assert times==sorted(times)
 assert cpus==j['vcpus'] and len(cpus)==4 and sorted(x['cpu-index'] for x in cpus)==list(range(4))
 before=(d/'before.dtb').read_bytes();after=(d/'guest.dtb').read_bytes();pre=(d/'preboot.dtb').read_bytes();hdr=(d/'header.bin').read_bytes();assert hdr==before[:40] and len(before)==struct.unpack_from('>I',hdr,4)[0];assert pre==after and sha(after)==j['guest_dtb_sha256']==j['mutated_sha256'] and sha(before)==j['before_sha256'];assert [x['val'] for x in dumps[:4]]==[0x40000000]*4 and [x['size'] for x in dumps[:4]]==[40,len(before),len(before),len(before)]
 *_,nodes,old=inspect(before);*_,nodes2,props=inspect(after);assert nodes<=nodes2 and all(props[k]==v for k,v in old.items());case=j['case'];assert (before==after)==(case=='control')
 if case!='control':
  parent='/reserved-memory@0' if case=='noncanonical-container' else '/reserved-memory';child=parent+'/probe@44000000';assert parent in nodes2 and child in nodes2
  assert props[parent,'ranges']==b'' and props[parent,'#address-cells']==props[parent,'#size-cells']==struct.pack('>I',2)
  if case=='enabled-dynamic':assert props[child,'size']==struct.pack('>Q',4096) and (child,'reg') not in props
  else:assert props[child,'reg']==struct.pack('>QQ',0x44000000,4096)
  for label,loc,status in [('malformed-parent',parent,b'okay\0disabled\0'),('malformed-child',child,b'okay\0\0'),('disabled-parent',parent,b'disabled\0'),('disabled-child',child,b'disabled\0'),('missing-nul',child,b'okay')]:
   if case==label:assert props[loc,'status']==status
 trace=json.loads((d/'gdb-rsp.json').read_text());writes=[]
 for i,t in enumerate(trace):
  m=re.fullmatch(r'M([0-9a-f]+),([0-9a-f]+):([0-9a-f]+)',t['send'])
  if m:
   addr,n,b=int(m[1],16),int(m[2],16),bytes.fromhex(m[3]);off=addr-0x40000000;assert len(b)==n and 0<=off<=len(after)-n and b==after[off:off+n] and t['recv']=='OK';assert trace[i-1]=={'send':f'm{addr:x},{n:x}','recv':before[off:off+n].hex()} and trace[i+1]=={'send':f'm{addr:x},{n:x}','recv':b.hex()};writes.append((off,n))
 assert all(any(a<=i<a+n for a,n in writes) for i,(x,y) in enumerate(zip(before,after)) if x!=y)
 dec=FrameDecoder();uart=b''.join(dec.feed((d/'serial.bin').read_bytes()));assert uart==(d/'serial.txt').read_bytes() and not(dec.loss or dec.corrupt or dec.buffer);assert (b'PLATFORM_OK' in uart)==positive and (b'SMP_SELFTEST_PASS' in uart)==positive;assert j['platform_ok']==positive and j['fixture_pass']==positive
 if positive:
  result=validate(uart,(d/'native-page.bin').read_bytes(),len(cpus));assert result==j['validation'];assert result['cpus']==4 and result['initial_control']==1 and result['initial_business']==14
 else:
  result=None;lo,hi=unwind(elf);assert not uart
  for k in ('pc','x30'):
   x=j['cpu0_stop_registers'][k];assert lo<=x['value']<hi and x['value']==int.from_bytes(bytes.fromhex(x['raw']),'little'); assert any(t['send']==f"p{x['regnum']:x}" and t['recv']==x['raw'] for t in trace)
 return dict(run=run_name,scope=kind,case=case,ram_mib=ram,elf_sha256=sha(raw_elf),dtb_sha256=sha(after),expected_accept=positive,frames=dec.frames,qmp_pairs=len(ids),events=len(events),gdb_write_blocks=len(writes),result='fixture_validated' if positive else 'rejected_unwind',validation=result)

rows=[];positive_cases={'control','static','disabled-parent','disabled-child'}
for d in sorted((ev/'native').iterdir()):
 if not d.is_dir() or d.name.endswith('incomplete'):continue
 assert (d.parent/(d.name+'.exit')).read_text().strip()=='0';m=d.name.split('-')[0];case=json.loads((d/'summary.json').read_text())['case'];rows.append(audit(d,ev/f'smp-candidate-{m}.elf',new_tree,1024 if m=='1g' else 256,case in positive_cases,d.name,'new'))
for group in ('base','candidate'):
 for d in sorted((prev/group).glob('*/summary.json')):
  d=d.parent;case=json.loads((d/'summary.json').read_text())['case']; rows.append(audit(d,prev/('smp-base.elf' if group=='base' else 'smp-candidate.elf'),old_handoff['base_tree'] if group=='base' else old_tree,256,group=='base' or case in positive_cases,group+'/'+d.name,'historical'))
assert len([r for r in rows if r['scope']=='new'])==28 and len([r for r in rows if r['scope']=='historical'])==24
# Verify host probe output (actual separate compiled candidate parser) corresponds to each new DTB.
for m in ('256','1g'):
 with (ev/f'host-parse-{m}.tsv').open() as f: host={r['case']:r for r in csv.DictReader(f,delimiter='\t')}
 match=[r for r in rows if r['scope']=='new' and r['run'].startswith(m+'-')];assert len(host)==len(match)
 for r in match:
  h=host[r['run']];c=r['case'];assert (h['parse']=='OK')==r['expected_accept']
  if c=='static':assert (h['reserved_count'],h['pool_start'])==('1','0x44001000')
  elif r['expected_accept']:assert (h['reserved_count'],h['pool_start'])==('0','0x44000000')
  else:assert h['parse']=={'malformed-parent':'String','malformed-child':'String','missing-nul':'String','noncanonical-container':'Structure','enabled-dynamic':'Unsupported'}[c]
  r['host_parser']=h
counts={}
for kind in ('new','historical'):
 rr=[x for x in rows if x['scope']==kind];counts[kind]={'runs':len(rr),'positive':sum(x['expected_accept'] for x in rr),'negative':sum(not x['expected_accept'] for x in rr),'frames':sum(x['frames'] for x in rr),'qmp_pairs':sum(x['qmp_pairs'] for x in rr),'events':sum(x['events'] for x in rr),'gdb_write_blocks':sum(x['gdb_write_blocks'] for x in rr)}
print(json.dumps({'counts':counts,'rows':rows},indent=2))
