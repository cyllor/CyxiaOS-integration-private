from pathlib import Path
from itertools import product
import re,sys
base=Path(sys.argv[1]); q=(base/'crates/kernel-core/src/v0301_candidate/quota.rs').read_text(); p=(base/'crates/kernel-core/src/v0301_candidate/page_transfer.rs').read_text()
qprod=q.split('#[cfg(test)]',1)[0]; pprod=p.split('#[cfg(test)]',1)[0]
anchors=[(qprod,'self.credit_slots |= slots;'),(qprod,'self.shards |= shard;'),(qprod,'self.shards & shard != 0 || self.credit_slots & slots != 0'),(qprod,'credits.completion_slots = slots;'),(qprod,'self.completion_slots & (1 << slot) == 0'),(qprod,'if self.quota_table != 0 {'),(qprod,'group.pages -= grant.pages;'),(qprod,'group.credits -= grant.credits;'),(qprod,'Physical inventory is transferred, not'),(qprod,'self.physical_free = free;'),(pprod,'pub fn register_shard_quotas'),(pprod,'self.quotas.register(')]
for src,s in anchors: assert s in src,s
assert len(re.findall(r'self\.credit_slots\s*(?:[|&^]?=)',qprod))==1
assert len(re.findall(r'\bcredits\.completion_slots\s*=',qprod))==1
print('source anchors 12/12; root credit-mask mutation only OR registration; local credit mask assignment only at registration')
# Arithmetic screen only, not a Rust implementation or a frozen policy.
# q=existing subject allowance available to this request, r=verified free ordinary slots at root.
n=0
for low,high,batch in ((1,4,4),(8,32,32)):
 for f,d,u,r in product(range(high+1),repeat=4):
  if f>low: continue
  amount=min(high-f,batch,d,u,r)
  assert 0<=amount<=batch and f+amount<=high and amount<=d and amount<=u and amount<=r
  if not (d and u and r): assert amount==0
  n+=1
print('bounded replenishment arithmetic cases:',n)
# Cases illustrate separate physical and subject dimensions; no synthetic slot creation.
for f,d,u,r in [(0,4,0,4),(0,4,4,0),(0,4,4,4),(1,4,4,4)]:
 print('credit free/demand/subject/root=',(f,d,u,r),'bound=',min(4-f,4,d,u,r))
print('static registration cannot reassign ordinary slot ownership; page transfer alone does not move subject allowance')
print('scope: exact unpatched source anchors and arithmetic only; no actual refill, proof, Rust test, or new authorization')
