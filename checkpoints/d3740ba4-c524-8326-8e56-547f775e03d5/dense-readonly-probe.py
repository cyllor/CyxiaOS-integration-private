"""Synthetic stopped readback replay, not guest or hardware evidence."""
import json, tempfile
from pathlib import Path
from unittest.mock import patch
import verify_v020_production as v
import v020_frame_meta as fm
BASE=0x40000000; PAGE=4096; COUNT=262144; MAX=(1<<64)-1
TABLE=0x44000000; SIZE=COUNT*fm.FRAME_ROW.size; POOL=8*1024*1024
CONTROL=TABLE+SIZE; PROGRESS=CONTROL+POOL; PROBE=PROGRESS+POOL
FIXED=(PROBE-BASE)//PAGE
ROW=fm.FRAME_ROW; FREE=(0xffffffff,0,0,0,0,0,0,0)
class Readback:
    def __init__(self,raw,sample): self.raw=raw; self.sample=sample
    def execute(self,cmd,args):
        assert cmd=='pmemsave'
        payload={TABLE:self.raw,PROBE:self.sample}[args['val']]
        assert len(payload)==args['size']
        Path(args['filename']).write_bytes(payload)
def symbol_stub(image,name):
    if name in ('__sec_n_dma_start','__sec_n_dma_end'): return {'pa':BASE}
    raise ValueError('missing symbol '+name)
def replay(kind):
    raw=bytearray(ROW.pack(*fm.PERMANENT_ROW)*FIXED+ROW.pack(*FREE)*(COUNT-FIXED))
    prev=1; gen=2; n=FIXED; sample=bytes(PAGE)
    def setrow(index,row): ROW.pack_into(raw,index*ROW.size,*row)
    if kind=='free-max': setrow(FIXED+1,(0xffffffff,0,0,MAX,0,0,0,0))
    if kind=='dirty-max': setrow(FIXED+1,(0xffffffff,8,0,MAX,0,0,0,0))
    if kind=='probe-max': prev=MAX-1; gen=MAX
    if kind=='legal-free-max-minus-one': setrow(FIXED+1,(0xffffffff,0,0,MAX-1,0,0,0,0))
    if kind=='legal-permanent-max': setrow(FIXED+1,(0xffffffff,4,0,MAX,0,0,0,0)); n+=1
    if kind=='invalid-ref': setrow(FIXED+1,(0xffffffff,0,0,1,1,0,0,0))
    if kind=='nonzero-scrub': sample=b'\x01'+bytes(PAGE-1)
    setrow(FIXED,(0xffffffff,0,0,gen,0,0,0,0))
    def witness(name,*x): return f'{name} a={x[0]} b={x[1]} c={x[2]}'
    lines=[witness('V020_SEC_M_DENSE_FRAME_'+k,*x) for k,x in [('TABLE',(TABLE,COUNT,SIZE)),('POOLS',(CONTROL,PROGRESS,POOL)),('ROWS',(n,COUNT-n,0)),('OWNER',(7,11,1)),('REVOKE',(PROBE,prev,gen))]]
    lines.append(witness('V020_PROD_PIE_ROLE',11,1,0))
    with tempfile.TemporaryDirectory() as folder,patch.object(v,'queue_dma_rows',lambda q,i,r,d:fm.queue_dma_rows(q,i,r,d,find=symbol_stub)):
        try: result=v.dense_frame_meta(Readback(raw,sample),Path(folder),lines,n,b'',set()); return {'accepted':True,'free_rows':result['free_rows'],'probe_generation':result['frame_generation']}
        except ValueError as e: return {'accepted':False,'error':str(e)}
for kind in ['legal','legal-free-max-minus-one','legal-permanent-max','invalid-ref','nonzero-scrub','free-max','dirty-max','probe-max']:
    r=replay(kind); expected=kind.startswith('legal'); print(json.dumps({'case':kind,'expected_accept':expected,**r,'matches_contract':expected==r['accepted']}),flush=True)
