#!/usr/bin/env python3
"""Decode compact raw event evidence; verify every original byte digest."""
import hashlib,io,json,lzma,pathlib,struct,sys,tarfile,zlib
NS=1_000_000_000

def need(cond,msg):
    if not cond:raise ValueError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def get(f):
    v=0
    for s in range(0,70,7):
        c=f.read(1);need(len(c)==1,'truncated varint');c=c[0];v|=(c&127)<<s
        if c<128:need(v<2**64,'varint range');return v
    raise ValueError('varint overflow')
def decode(data):
    f=io.BytesIO(data);count=get(f);need(count<=100000,'event count');last=0;slot=0;pos=0;events=[]
    for _ in range(count):
        q=f.read(1);need(q in (b'\x00',b'\x01',b'\x02'),'event kind');a=last+get(f)
        if q==b'\x00':e=dict(kind='decision',slot=slot,at_ns=a);slot+=1;last=a
        elif q==b'\x01':last=a+get(f);e=dict(kind='write',slot=slot-1,begin_ns=a,end_ns=last,payload_hex='7374617475730a',written=7)
        else:last=a+get(f);n=get(f);e=dict(kind='read',begin_ns=a,end_ns=last,offset=pos,length=n);pos+=n
        events.append(e)
    need(not f.read(1),'extra event bytes');return events

def project(meta,events,raw):
    records=[];chunks=[];pos=0;buffer=b'';partial=b'';pending=None;next_write=None;seq=0;session=None;last=0;lines=[]
    start=meta['start_ns'];rate=meta['rate'];period=meta['period_ns'];end=start+11*NS
    for e in events:
        k=e['kind'];a=e['at_ns'] if k=='decision' else e['begin_ns'];b=a if k=='decision' else e['end_ns'];need(last<=a<=b,'event order');last=b
        need(next_write is None or k=='write','missing write')
        if k=='decision':
            i=len(records);planned=start+i*period;need(e['slot']==i and a>=planned,'decision');r=dict(slot=i,phase='warmup' if i<rate else 'measure',planned_ns=planned,decision_ns=a);records.append(r)
            if a>=planned+period or (i>=rate and a>=end):r['result']='MISSED_HOST_SLOT'
            elif pending is not None:r.update(result='MISSED_PENDING',pending_slot=pending['slot'])
            else:next_write=r
        elif k=='write':
            need(next_write is not None and pending is None and e['slot']==next_write['slot'],'write order');next_write.update(send_ns=a,write_end_ns=b,result='PENDING');pending=next_write;next_write=None
        else:
            n=e['length'];need(e['offset']==pos and 0<n<=len(raw)-pos,'read extent');chunks.append(dict(offset=pos,length=n,read_ns=b));buffer+=raw[pos:pos+n];pos+=n
            while len(buffer)>=24:
                magic,version,cpu,length,ss,cur=struct.unpack_from('<4sBBHQQ',buffer);need(magic==b'CYX1' and version==1 and cpu==0 and length<=96 and ss>0 and cur==seq+1 and (session is None or session==ss),'frame identity');size=28+length
                if len(buffer)<size:break
                frame=buffer[:size];buffer=buffer[size:];need(zlib.crc32(frame[:-4])==struct.unpack_from('<I',frame,size-4)[0],'frame crc');seq=cur;session=ss;partial+=frame[24:-4]
                while b'\n' in partial:
                    line,partial=partial.split(b'\n',1);line=line.decode('ascii').rstrip('\r');lines.append(line)
                    if line.startswith('V020_RESIDENT_STATUS '):
                        parts=line.split();v=[int(x.split('=')[1]) for x in parts[1:]];need(pending is not None and v[:2]==[15,0] and len(v)==3,'response');pending.update(result='OK',recv_ns=b,response=v);pending=None
    need(pos==len(raw) and not buffer and not partial and next_write is None and len(records)==11*rate and seq==meta['frames'],'stream extent')
    if pending is not None:pending['result']='NO_RESPONSE_BY_DRAIN'
    meta['chunks']=chunks;meta['events']=events;meta['records']=records
    return (json.dumps(meta,indent=2)+'\n').encode(), ('\n'.join(lines)+'\n').encode()

def unpack(inp,out):
    out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True)
    with tarfile.open(inp,'r:xz') as t:
        members=t.getmembers();need(len(members)==5 and {m.name for m in members}=={'manifest.json','meta.json','events.bin','serial.bin','stderr.log'} and all(m.isfile() and m.size<=2_000_000 for m in members),'archive members');p={m.name:t.extractfile(m).read() for m in members}
    manifest=json.loads(p['manifest.json']);meta=json.loads(p['meta.json']);name=next(k[:-5] for k in manifest if k.endswith('.json'));need(name in ('20-event','60-event'),'file names')
    j,txt=project(meta,decode(p['events.bin']),p['serial.bin']);files={name+'.json':j,name+'-serial.bin':p['serial.bin'],name+'-serial.txt':txt,name+'-stderr.log':p['stderr.log']};need(set(files)==set(manifest),'manifest files')
    for k,b in files.items():need(manifest[k]==dict(bytes=len(b),sha256=digest(b)),'original digest');(out/k).write_bytes(b)
    print('verified original files:',len(files))
if __name__=='__main__':
    unpack(*sys.argv[1:])
