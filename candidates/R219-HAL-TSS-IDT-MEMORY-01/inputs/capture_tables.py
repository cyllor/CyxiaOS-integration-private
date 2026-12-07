"""Proposed read-only QEMU diagnostic. No production changes or formal verdict."""
import argparse, hashlib, json, os, pathlib, re, struct, subprocess, sys, time
P=pathlib.Path
HEAD='6a5d74d5877caaba7731b51dbe1fdcdadf95556c'
TREE='58b8e6bd23b877db26577218b3b406ea438904c8'
ELF='47f85c327028fcd4723a5c01a3ea7388a3fefbfb2f60959339f6584e64718faf'
BOOT='d95593c19c7fe2b06a4f4022b7465691f68ede1ec2248d99e4b71aa5140bf6fe'
QEMU='395dc7cd0b8078980b508fe379165c2f8e66a63d4a2a5cce0070957cb62b84b5'
BASE=0xffff8000003669f0
SIZE=4256

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def sha(b): return hashlib.sha256(b).hexdigest()
def write(p,o): p.write_text(json.dumps(o,indent=2,sort_keys=True)+'\n')
def tops(i):
    if i==0: return (0xffff800000c16000,0xffff800000c1b000)
    s=0xffff8000005b1000+(i-1)*0x1f000
    return s+0x1a000,s+0x1f000

def verify(raw,i,handlers):
    b=BASE+i*SIZE
    require(len(raw)==SIZE,'table size')
    t=bytearray(104); rsp,ist=tops(i)
    struct.pack_into('<Q',t,4,rsp);struct.pack_into('<Q',t,36,ist);struct.pack_into('<H',t,102,104)
    require(raw[:104]==t,'TSS fields cpu '+str(i))
    g=struct.unpack_from('<7Q',raw,104)
    expected=(0,0x00af9a000000ffff,0x00cf92000000ffff,0x00cff2000000ffff,0x00affa000000ffff)
    require(g[0]==0 and all((g[j]&~(1<<40))==expected[j] for j in range(1,5)),'GDT segments')
    lo,hi=g[5:]; base=((lo>>16)&65535)|((lo>>32)&255)<<16|((lo>>56)&255)<<24|(hi&0xffffffff)<<32
    limit=(lo&65535)|((lo>>48)&15)<<16
    require(base==b and limit==103 and (lo>>40)&255==0x8b and (lo>>52)&15==0 and hi>>32==0,'selected busy TSS descriptor')
    for v,h in enumerate(handlers):
        low,sel,ist,attr,mid,high,res=struct.unpack_from('<HHBBHII',raw,160+16*v)
        require((low|(mid<<16)|(high<<32))==h and sel==8 and ist==(1 if v==8 else 0) and attr==(0xee if v==128 else 0x8e) and res==0,'IDT gate '+str(v))
    return {'cpu':i,'tss_base':hex(base),'rsp0':hex(rsp),'ist1':hex(tops(i)[1]),'gdt_access':hex((lo>>40)&255),'idt_gates':256}

def handlers_from_elf(elf):
    raw=elf.read_bytes();require(sha(raw)==ELF,'ELF identity')
    syms={}
    for line in subprocess.check_output(['nm','-an',str(elf)],text=True).splitlines():
        p=line.split()
        if len(p)==3:
            try: syms[p[2]]=int(p[0],16)
            except ValueError: pass
    a=syms['x86_isr_table'];phoff=struct.unpack_from('<Q',raw,32)[0];sz,n=struct.unpack_from('<HH',raw,54)
    seg=[struct.unpack_from('<IIQQQQQQ',raw,phoff+j*sz) for j in range(n)]
    p,=[s for s in seg if s[0]==1 and s[3]<=a and a+384<=s[3]+s[5]]
    h=list(struct.unpack_from('<48Q',raw,p[2]+a-p[3]))
    return h+[syms['x86_isr_'+str(v if v in (128,239,240,241) else 255)] for v in range(48,256)]

def synthetic(i,h):
    b=BASE+i*SIZE; r=bytearray(SIZE);rsp,ist=tops(i)
    struct.pack_into('<Q',r,4,rsp);struct.pack_into('<Q',r,36,ist);struct.pack_into('<H',r,102,104)
    lo=103|(b&65535)<<16|((b>>16)&255)<<32|0x8b<<40|((b>>24)&255)<<56
    struct.pack_into('<7Q',r,104,0,0x00af9a000000ffff,0x00cf93000000ffff,0x00cff2000000ffff,0x00affa000000ffff,lo,b>>32)
    for v,a in enumerate(h):struct.pack_into('<HHBBHII',r,160+v*16,a&65535,8,int(v==8),0xee if v==128 else 0x8e,(a>>16)&65535,a>>32,0)
    return r

def selftest(h):
    count=0
    for i in range(4):
        r=synthetic(i,h);verify(r,i,h)
        for off in (4,36,102,104,144,149,160+8*16+4,160+128*16+5,160+255*16):
            m=bytearray(r);m[off]^=1
            try: verify(m,i,h)
            except RuntimeError: count+=1
            else: raise RuntimeError('negative control accepted')
    print('HOST_SYNTHETIC_ONLY: 4 valid, '+str(count)+' rejected; no Guest verdict')

def observe(q):
    state=q.execute('query-status');require(state['status']=='paused' and not state['running'],'not paused')
    inv=sorted(q.execute('query-cpus-fast'),key=lambda x:x['cpu-index'])
    require([x['cpu-index'] for x in inv]==list(range(4)) and len({x['qom-path'] for x in inv})==4,'CPU inventory')
    rows=[]
    for i in range(4):
        raw=q.execute('human-monitor-command',{'command-line':'info registers','cpu-index':i})
        def get(pattern):
            m=re.findall(pattern,raw,re.M);require(len(m)==1,'missing/ambiguous register');return tuple(int(x,16) for x in m[0])
        b=BASE+i*SIZE
        require(get(r'^TR\s*=\s*([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)')==(40,b,103),'TR identity')
        require(get(r'^GDT\s*=\s*([0-9a-fA-F]+)\s+([0-9a-fA-F]+)')==(b+104,55),'GDTR identity')
        require(get(r'^IDT\s*=\s*([0-9a-fA-F]+)\s+([0-9a-fA-F]+)')==(b+160,4095),'IDTR identity')
        rows.append(raw)
    return {'state':state,'inventory':inv,'registers':rows}

def run(a,h):
    require(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==HEAD,'checkout')
    require(subprocess.check_output(['git','rev-parse','HEAD^{tree}'],text=True).strip()==TREE,'tree')
    sys.path.insert(0,str(P('tools').resolve()))
    import os_x86, x86_64 as pc
    from native_session import DEFAULT_NATIVE_LOCK,idle_native_host,native_lease
    from storage import create_disk
    from verify_cdcf_pci_recovery import guest,require_pinned_qemu_version
    build=a.build.resolve(strict=True);qsrc=P(os.environ['RUNNER_TEMP'])/'qemu-source'
    qemu=(a.qemu or qsrc/'build/qemu-system-x86_64').resolve(strict=True)
    os.environ['CYXIA_PINNED_QEMU_FIRMWARE']=str((qsrc/'pc-bios').resolve(strict=True))
    out=a.output.resolve();out.mkdir()
    receipt={'status':'UNKNOWN','formal_verdict':False,'scope':'paused reference GDT/TSS/IDT memory, not exception execution','source_commit':HEAD,'source_tree':TREE,'run_id':os.environ.get('GITHUB_RUN_ID'),'attempt':os.environ.get('GITHUB_RUN_ATTEMPT')}
    try:
        m=os_x86.validate_build(build);require(m['control_plane']=='off' and 'graphics' in m['features'],'profile')
        require(sha((build/'boot.bin').read_bytes())==BOOT and sha(qemu.read_bytes())==QEMU,'binary identity')
        receipt.update(elf_sha256=ELF,boot_sha256=BOOT,qemu_sha256=QEMU,qemu=pc.qemu_identity(str(qemu)),build_manifest_sha256=sha((build/'build-manifest.json').read_bytes()),table_sha256={})
        require_pinned_qemu_version(receipt['qemu']['version'])
        require(receipt['qemu']['firmware']['bios256_sha256']=='ae6f6aa973aaccc143f57aa960fb035fd9de4daee4ad0cd713322f8c259e7650','firmware identity')
        with native_lease(DEFAULT_NATIVE_LOCK):
            idle_native_host();disk=create_disk(out/'blank.raw')
            with guest(out/'guest',build,disk,str(qemu)) as (console,q):
                require(re.search(rb'SYSTEM_CAPACITY[^\r\n]*\bcpus=4\s+dispatch_aps=3\b',console.raw),'CPU_READY')
                q.execute('stop');q.deadline=time.monotonic()+60
                try:
                    before=observe(q);write(out/'before.json',before);data={}
                    require('memsave' in {x['name'] for x in q.execute('query-commands')},'memsave unavailable')
                    for phase in ('first','second'):
                        for i in range(4):
                            p=out/f'{phase}-{i}.bin';q.execute('memsave',{'val':BASE+i*SIZE,'size':SIZE,'cpu-index':i,'filename':str(p)})
                            require(p.is_file() and p.stat().st_size==SIZE,'capture size');raw=p.read_bytes()
                            receipt['table_sha256'][p.name]=sha(raw)
                            if phase=='first':data[i]=raw
                            else:require(data[i]==raw,'capture changed')
                    after=observe(q);write(out/'after.json',after);require(before==after,'CPU state changed')
                    receipt['checks']=[verify(data[i],i,h) for i in range(4)];receipt['status']='CAPTURED_CHECKED'
                finally:q.deadline=None
    except Exception as e:
        receipt['error']=repr(e);raise
    finally:write(out/'receipt.json',receipt)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build',type=P,required=True);p.add_argument('--qemu',type=P);p.add_argument('--output',type=P);p.add_argument('--selftest',action='store_true');a=p.parse_args()
    h=handlers_from_elf(a.build/'kernel.elf')
    if a.selftest:selftest(h)
    else:
        require(a.output is not None,'arguments');run(a,h)
