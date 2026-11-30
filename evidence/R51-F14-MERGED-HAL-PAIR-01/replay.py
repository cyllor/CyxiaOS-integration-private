import base64,hashlib,json,lzma,pathlib,struct,zlib
p=pathlib.Path(__file__).resolve().parent
j=json.loads((p/'evidence.json').read_text());assert len(j['runs'])==2
for r in j['runs']:
 b=lzma.decompress(base64.b64decode(r['native_page_xz_b64'],validate=True));assert len(b)==4096 and hashlib.sha256(b).hexdigest()==r['native_page_sha256'];w=struct.unpack('<512Q',b);a,c,d,e=w[156:160];assert 0<a<=c<=d<=e and a<e;ns=lambda n:(n*1000000000+62500000-1)//62500000;target=[ns(d-c),ns(c-a+e-d),ns(e-a)];fault=int(target[0]>45000)|2*int(target[1]>5000)|4*int(target[2]>50000);assert target==r['target_ns'] and fault==r['target_fault'] and w[154]==r['bridge_overruns'] and w[155]==r['bridge_max_ns']; lines={};seq=0;session=None
 for x in r['selected_uart_frames_b64']:
  f=base64.b64decode(x,validate=True);magic,v,cpu,n,s,q=struct.unpack_from('<4sBBHQQ',f);assert magic==b'CYX1' and v==1 and cpu==0 and 0<n<=96 and n+28==len(f) and q>seq and s!=0 and (session is None or s==session) and zlib.crc32(f[:-4])==struct.unpack_from('<I',f,len(f)-4)[0];seq=q;session=s;t,*fields=f[24:-4].decode('ascii').split();assert t not in lines;lines[t]=[int(x.split('=')[1]) for x in fields]
 assert lines['V020_SEC_S_TARGET_LOCK']==target and lines['V020_SEC_S_TARGET_INSTALL']==[7,4,fault] and lines['V020_D01_BOOT_PROBE']==r['boot_ns'] and lines['V020_W11_POLICY_LOCK_METER'][1]==w[154]
 print(r['label'],target,fault)
assert j['runs'][0]['elf_sha256']==j['runs'][1]['elf_sha256'] and j['runs'][0]['qemu_sha256']==j['runs'][1]['qemu_sha256'] and j['runs'][0]['target_fault']==2 and j['runs'][1]['target_fault']==0
print('Focused diagnostic counterexample only; full UART sequence and physical timing not proven by this subset.')
