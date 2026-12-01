"""Replay representative R75 raw UART witness; not product or physical acceptance."""
import base64,hashlib,json,lzma,struct,sys,zlib
from pathlib import Path
p=Path(sys.argv[1]);parts=sorted(p.glob('part-*.b64'));z=base64.b64decode(''.join(x.read_text() for x in parts),validate=True)
assert hashlib.sha256(z).hexdigest()=='1e7c58bd7327b705f8d3f91e78066dbb94adf23b4ea0f00c9b55c3cb56549bfd'
b=lzma.decompress(z);assert hashlib.sha256(b).hexdigest()=='97d7fa383547e0be13a7fab49fb124a962c8319c79c0707cc82cedf225da368e'
x=json.loads(b);raw=base64.b64decode(x['raw_b64'],validate=True);assert hashlib.sha256(raw).hexdigest()==x['original_serial_sha256'];assert hashlib.sha256(x['qmp_jsonl'].encode()).hexdigest()==x['qmp_sha256']
proof=x['proof'];start=proof['schedule_start_ns'];period=proof['period_ns'];cutoff=proof['final_deadline_ns'];slots=x['slots'];assert len(slots)==proof['slots']==40 and period==5000000 and cutoff==start+39*period+500000000
assert proof['stop_confirmed'] and proof['mode']=='OPEN_LOOP_AGGREGATE_ONLY' and proof['request_hex']=='7374617475730a'
for i,(index,scheduled,decision,before,after) in enumerate(slots):assert index==i and scheduled==start+i*period<=decision<=before<=after
buf=b'';off=0;last=0;seq=0;session=None;frames=[]
for pos,n,t in x['chunks']:
 assert pos==off and 0<n<=len(raw)-off and t>=last;off+=n;last=t;buf+=raw[pos:pos+n]
 while len(buf)>=24:
  magic,version,cpu,length,s,k=struct.unpack_from('<4sBBHQQ',buf);assert magic==b'CYX1' and version==1 and cpu==0 and length<=96 and s>0
  if len(buf)<28+length:break
  f=buf[:28+length];buf=buf[28+length:];assert zlib.crc32(f[:-4])==struct.unpack_from('<I',f,len(f)-4)[0];assert k==seq+1 and (session is None or session==s);seq=k;session=s;frames.append((t,f[24:-4].decode('ascii').rstrip('\n')))
assert off==len(raw) and not buf and seq==proof['frames']
status=[(t,s) for t,s in frames if s.startswith('V020_RESIDENT_STATUS ')];assert all(t>=slots[0][-1] and s.startswith('V020_RESIDENT_STATUS a=15 b=0 c=') for t,s in status)
q=[json.loads(s) for s in x['qmp_jsonl'].splitlines()];send={r['message']['id']:r['message'] for r in q if r['direction']=='send'};recv={r['message']['id']:r['message'] for r in q if r['direction']=='receive' and 'id' in r['message']};assert send.keys()==recv.keys();stop=[i for i,r in send.items() if r['execute']=='stop'];query=[i for i,r in send.items() if r['execute']=='query-status'];assert len(stop)==len(query)==1 and stop[0]<query[0] and recv[query[0]]['return']['running'] is False
within=sum(t<=cutoff for t,s in status);window=sum(t<start+len(slots)*period for t,s in status);assert (len(status),within,window)==(37,37,13)
print(json.dumps({'offered_writes':len(slots),'within_send_window':window,'within_cutoff':within,'unaccounted_at_cutoff':len(slots)-within,'frames':seq,'raw_uart_bytes':len(raw),'post_cutoff':len(status)-within,'scope':'aggregate observed UART replies only; per-request latency NOT_RUN'},sort_keys=True))
