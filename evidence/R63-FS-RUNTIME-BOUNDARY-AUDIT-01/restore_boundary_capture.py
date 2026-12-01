#!/usr/bin/env python3
"""Stopped-guest read-only observation of the RESTORE boundary plus B3 scheduler evidence.
Uses only disposable test media; no memory writes, no altered budgets, no guest code changes.
"""
import hashlib,json,os,select,struct,subprocess,sys,time,tempfile
from pathlib import Path
from transport import FrameDecoder
from check_elf import symbol
from run_qemu import Qmp
from v020_production_qemu import connect_qmp,shutdown,sha
from verify_v020_role_recovery import dump
from verify_smp import boot_ram_mib
b,disk,out=map(Path,sys.argv[1:4]);out.mkdir();elf=b/'sameboot/kernel.elf';qemu=b/'tool/qemu/qemu-system-aarch64';ram=boot_ram_mib(elf.read_bytes());data=bytearray();dec=FrameDecoder();lines=[]
# Resolve private symbols against the exact built ELF, not guessed RAM offsets.
syms=subprocess.check_output(['readelf','-sW',str(elf)],text=True).splitlines();locations={}
for module,names in [('client_read',['LIVE_VIEW','QUIESCENT','FILE_BOOT_EPOCH','FILE_LIVE_EPOCH','FILE_CAP_REVISION','FILE_SERVICE_GENERATION','FILE_ACL_HOME']),('durable',['PHASE','FENCED'])]:
 for name in names:
  matches=[row.split()[-1] for row in syms if 'OBJECT' in row and 'file_owner' in row and module in row and str(len(name))+name+'17h' in row]
  if len(matches)!=1:raise ValueError((module,name,matches))
  locations[module+'.'+name]={'name':matches[0],**symbol(elf.read_bytes(),matches[0])}
for name in ['V020_SIGNED_FILE_OWNER_EVIDENCE','V020_SIGNED_FILE_READ_CUSTODY','V020_G1_FILE_RUNTIME_RECEIPTS','V020_SIGNED_BUSINESS_RETIRED','V020_G1_FILE_OWNER_BUDGET','V020_G1_FILE_OWNER_WINDOWS']:
 locations[name]={'name':name,**symbol(elf.read_bytes(),name)}
result={'before_sha256':sha(disk),'qemu_sha256':sha(qemu),'elf_sha256':sha(elf),'locations':locations};q=None;proc=None;conn=None;target=False;deadline=time.monotonic()+25
with tempfile.TemporaryDirectory(prefix='cyx-gate-') as td,(out/'qemu-stderr.log').open('wb') as err:
 sock=Path(td)/'qmp';argv=[str(qemu),'-machine','virt-10.2,gic-version=2,secure=off,virtualization=off','-cpu','cortex-a53','-smp','4','-m',f'{ram}M','-accel','tcg,thread=multi','-display','none','-monitor','none','-nic','none','-serial','stdio','-kernel',str(elf),'-no-reboot','-global','virtio-mmio.force-legacy=false','-drive',f'file={disk},if=none,id=scratch,format=raw,cache=none','-device','virtio-blk-device,drive=scratch','-qmp',f'unix:{sock},server=on,wait=off'];result['argv']=argv
 try:
  proc=subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=err);conn=connect_qmp(proc,str(sock),deadline);q=Qmp(conn);assert 'QMP' in q.receive(deadline);q.execute('qmp_capabilities')
  while time.monotonic()<deadline and proc.poll() is None:
   if select.select([proc.stdout],[],[],.05)[0]:
    chunk=os.read(proc.stdout.fileno(),65536)
    if not chunk:break
    data.extend(chunk);lines.extend(x.decode('ascii').rstrip('\n') for x in dec.feed(chunk));assert len(data)<2**21
   target=any(x.startswith('V020_G1_SNAPSHOT_RESTORED_FROZEN ') for x in lines)
   if target or any(x.startswith('V020_STARTUP state=SECURE_DEGRADED') for x in lines):break
  q.execute('stop');result['blockstats']=q.execute('query-blockstats');result['readback']={}
  for name,loc in locations.items():
   raw=dump(q,out/(name+'.bin'),loc['pa'],loc['size']);result['readback'][name]=[int.from_bytes(raw[i:i+8],'little') for i in range(0,len(raw),8)]
 except Exception as e:result['error']=repr(e)
 finally:
  if proc is not None:shutdown(proc,q);result['qemu_returncode']=proc.returncode
  if q is not None:(out/'qmp.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in q.transcript))
  if conn:conn.close()
(out/'serial.bin').write_bytes(data);(out/'serial.txt').write_text('\n'.join(lines)+'\n')
result.update(after_sha256=sha(disk),frames=dec.frames,loss=dec.loss,corrupt=dec.corrupt,target=target,classification='RESTORE_BOUNDARY_OBSERVED' if target else 'PRECONDITION_OR_TIMEOUT')
(out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:result.get(k) for k in ('target','readback','error','frames','loss','corrupt','before_sha256','after_sha256')},indent=2));sys.exit(0 if target and 'error' not in result else 1)
