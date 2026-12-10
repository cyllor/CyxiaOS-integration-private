#!/usr/bin/env python3
"""Independent narrow oracle for R289's one-file CYXRAM01 v1 scratch experiment.
Not a general recovery parser, product test, authority decision or formal verdict.
Source reference: 474e9f83568b3282eb35ba51d0e1ec1b75082cdc,
crates/ai-fs/src/checkpoint.rs and crates/driver-virtio/src/snapshot.rs.
"""
import struct, zlib, re
SIZE=2*1024*1024
SECTOR=512
SLOT=768*SECTOR
OLD=b'cdcf-prior-committed'
NEW=b'r289-fresh-probe'
OLD_PATH=b'/cdcf-state'
NEW_PATH=b'/r289-new'
COUNTERS=('rd_operations','wr_operations','wr_bytes','flush_operations','failed_rd_operations','failed_wr_operations','failed_flush_operations')

def require(cond, why):
    if not cond: raise ValueError(why)

def decode_single_v1(payload):
    require(144<=len(payload)<=SLOT-SECTOR,'payload length')
    require(payload[:8]==b'CYXRAM01','RAMFS magic')
    version,count,revision=struct.unpack_from('<IIQ',payload,8)
    require(version==1 and count==1 and revision>0,'not the frozen one-file v1 experiment')
    require(payload[24:32]==bytes(8),'RAMFS reserved')
    kind,path_len,mode,serial,length=struct.unpack_from('<BBHQI',payload,32)
    require(kind==1 and 2<=path_len<96 and mode & ~0o7777==0 and 0<serial<2**64-1 and serial<=revision,'record identity')
    path=payload[48:48+path_len]
    require(path in (OLD_PATH,NEW_PATH) and not any(payload[48+path_len:144]),'path or padding')
    require(length==len(payload)-144,'exact record boundary')
    return dict(version=version,count=count,revision=revision,kind=kind,path=path,mode=mode,serial=serial,data=payload[144:])

def committed_payload(raw):
    require(len(raw)==SIZE,'disk length')
    h=raw[:SECTOR]
    require(h[:8]==b'CYXSNAP1','snapshot magic')
    fmt,sector,gen,length,crc=struct.unpack_from('<IIQII',h,8)
    require((fmt,sector,gen)==(1,SECTOR,1) and 0<length<=SLOT-SECTOR,'snapshot header identity')
    require(not any(h[32:508]) and zlib.crc32(h[:508])==int.from_bytes(h[508:],'little'),'snapshot header CRC/reserved')
    p=raw[SECTOR:SECTOR+length]
    require(zlib.crc32(p)==crc,'payload CRC')
    return p

def counters_valid(s):
    return isinstance(s,dict) and set(s)==set(COUNTERS) and all(type(v) is int and v>=0 for v in s.values())

def classify(raw,initial,marker,before,after,returncode,marker_bytes=None):
    if type(returncode) is not int or returncode!=0: return 'UNKNOWN_CLEANUP'
    if not(counters_valid(before) and counters_valid(after)): return 'UNKNOWN_COUNTERS'
    if any(after[k]<before[k] for k in COUNTERS): return 'UNKNOWN_COUNTERS'
    if len(initial)!=SIZE or len(raw)!=SIZE: return 'UNKNOWN_MEDIA_SIZE'
    if marker=='reject': return 'REJECTED_UNCHANGED' if raw==initial and before==after else 'INCONSISTENT_REJECTION'
    if marker!='durable': return 'UNKNOWN_CHECKPOINT'
    try:
        payload=committed_payload(raw)
        require(type(marker_bytes) is int and marker_bytes==len(payload),'UART/header length mismatch')
        file=decode_single_v1(payload)
        require(file['path']==NEW_PATH and file['data']==NEW,'wrong file or value')
        sectors=(len(payload)+SECTOR-1)//SECTOR
        end=SECTOR+sectors*SECTOR
        require(not any(raw[SECTOR+len(payload):end]),'nonzero written sector padding')
        require(raw[end:]==initial[end:],'mutation outside declared write set')
        delta={k:after[k]-before[k] for k in COUNTERS}
        expected=dict.fromkeys(COUNTERS,0)
        expected.update(wr_operations=sectors+1,wr_bytes=(sectors+1)*SECTOR,flush_operations=2)
        require(delta==expected,'device counter delta')
    except (ValueError,struct.error):
        return 'INCONSISTENT_DURABLE'
    return 'NEW_DURABLE_G1'

# Only completed full UART lines; never a truncated prefix or arbitrary substring.
TERMINAL=rb'^(?:STORAGE_CHECKPOINT_REJECT [^\r\n]+|STORAGE_DURABLE generation=1 slot=0 bytes=[1-9]\d* flushes=2 MECHANISM|STORAGE_RECOVERY operation=Flush result=unknown[^\r\n]*)\r?\n'

def terminal(raw):
    hits=list(re.finditer(TERMINAL,raw,re.M))
    require(len(hits)==1,'missing or ambiguous terminal marker')
    line=hits[0].group(0)
    if line.startswith(b'STORAGE_DURABLE'):
        return 'durable',int(re.search(rb' bytes=(\d+) ',line)[1])
    return ('reject' if line.startswith(b'STORAGE_CHECKPOINT_REJECT') else 'unknown'),None
