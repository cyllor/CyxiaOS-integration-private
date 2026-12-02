"""Replay selected R83 registers-1 raw witness; not formal timing proof."""
import hashlib, re, struct, zlib, sys, json
from pathlib import Path
D=Path(sys.argv[1] if len(sys.argv)>1 else '.')
def need(c):
    if not c: raise ValueError('invalid selected witness')
def read(name,digest):
    b=(D/name).read_bytes();need(hashlib.sha256(b).hexdigest()==digest);return b
raw=read('registers-1/serial.bin','d92f25b564b6f51898fe7179b6d6ffd398e909cdac6969a46663d6c78d4c5ea3')
page=read('registers-1/native-page.bin','bbdc6b2eb664760e50ffe083d387c86223c2c3d645acb932a525299a37660643')
trace=read('registers-1/meter.trace','80a354c3a6ba6ad36d77b78d27311902af8704aaa78995bf7b1e43baecfba169').decode()
body=read('try-commit-body.bin','9a0e2f84dafed53eb8bcb0d8e372fd68c66077261a3f47231b66e9b810573bf1')
base=0xffffffc0402a8a44; offsets=(0,12,16,20,28,40,48,60,68,76,104)
blocks=re.findall(r'0x([0-9a-f]+):\s*\n((?:OBJD-T: [0-9a-f]+\n)+)',trace)
need(tuple(int(pc,16)-base for pc,_ in blocks)==offsets)
for pc,t in blocks:
    b=bytes.fromhex(t.replace('OBJD-T: ',''));o=int(pc,16)-base;need(body[o:o+len(b)]==b)
rs=trace.split('Trace 0: ')[1:];need(len(rs)==22)
parsed=[]
for r in rs:
    pc=int(re.search(r'\bPC=([0-9a-f]+)',r)[1],16);p=int(re.search(r'PSTATE=([0-9a-f]+)',r)[1],16)
    regs={int(k):int(v,16) for k,v in re.findall(r'\bX(\d\d)=([0-9a-f]{16})\b',r.split('----------------')[0])}
    need(len(regs)==31 and regs[24]==62500000);parsed.append((pc-base,r.split()[0],p,regs))
need(tuple(x[0] for x in parsed)==offsets*2 and [x[1] for x in parsed[:11]]==[x[1] for x in parsed[11:]])
res=[]
for start in (0,11):
    c=parsed[start:start+11];need([bool(x[2]&128) for x in c]==[False,False,False,True,True,True,True,True,False,False,False])
    ticks=[c[i][3][reg] for i,reg in ((2,11),(5,12),(7,13),(9,14))];need(ticks==[c[10][3][j] for j in range(11,15)])
    a,b,d,e=ticks;need(0<a<=b<=d<=e);res.append({'ticks':ticks,'ns':[(d-b)*16,(b-a+e-d)*16,(e-a)*16]})
need(tuple(res[1]['ticks'])==struct.unpack_from('<4Q',page,156*8))
pos=0;seq=0;session=None;text=b''
while pos<len(raw):
    magic,ver,cpu,n,s,q=struct.unpack_from('<4sBBHQQ',raw,pos);end=pos+28+n
    need(magic==b'CYX1' and ver==1 and cpu==0 and n<=96 and q==seq+1 and end<=len(raw) and s>0 and session in (None,s))
    need(zlib.crc32(raw[pos:end-4])==struct.unpack_from('<I',raw,end-4)[0]);session=s;seq=q;text+=raw[pos+24:end-4];pos=end
for r,label in zip(res,(b'V020_D01_BOOT_PROBE',b'V020_SEC_S_TARGET_LOCK')):
    m=re.findall(rb'^'+label+rb' a=(\d+) b=(\d+) c=(\d+)$',text,re.M);need(len(m)==1 and list(map(int,m[0]))==r['ns'])
print(json.dumps({'calls':res,'frames':seq,'scope':'QEMU_TCG_DIAGNOSTIC_ONLY'},sort_keys=True))
