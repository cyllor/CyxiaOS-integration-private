from pathlib import Path
import sys, json, collections
sys.path.insert(0,str(Path(sys.argv[1])/'tools'))
from transport import FrameDecoder
rows=[]
for line in Path('terminal-streams.tsv').read_text().splitlines():
    p,loss,end,combined,extended=line.split('\t'); p,loss=int(p),int(loss)
    d=FrameDecoder()
    a=d.feed(bytes.fromhex(end))
    def state(new):
        return dict(payloads=[x.decode('ascii') for x in new],frames=d.frames,last=d.last,loss=d.loss,corrupt=d.corrupt,buffer=len(d.buffer))
    first=state(a)
    b=d.feed(bytes.fromhex(combined)[p:]); second=state(b)
    c=d.feed(bytes.fromhex(extended)[p+29:]); third=state(c)
    assert first['loss']==0
    assert (first['frames']==1)==(p==124)
    assert third['loss']==loss and third['frames']==(3 if p==124 else 2) and third['last']==3 and third['buffer']==0
    rows.append(dict(prefix=p,actual_drop=loss,terminal=first,after_next=second,after_third=third))
summary=dict(scenarios=len(rows),actual_terminal_drops=sum(r['actual_drop'] for r in rows),terminal_drops_visible_as_decoder_loss=sum(r['terminal']['loss'] for r in rows),next_valid_frame_held=[r['prefix'] for r in rows if r['after_next']['last']!=2],eventual_loss_matches=sum(r['after_third']['loss']==r['actual_drop'] for r in rows),limits='Actual production writer/encoder functions with synthetic short-write callback, actual host streaming decoder. Buffering is valid for an open stream; not a claim of decoder fault or signed/physical runtime reachability. No subsequent bytes means no sequence gap can establish terminal loss.')
Path('decoder-observations.json').write_text(json.dumps(dict(summary=summary,rows=rows),indent=2)+'\n')
print(json.dumps(summary,indent=2))
