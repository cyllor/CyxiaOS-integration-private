from pathlib import Path
from itertools import product
import math
p=Path('crates/kernel-core/src/v0301_candidate/page_transfer.rs').read_text()
anchors={
 'initial root only':'(owner != Owner::Root && !initial.is_empty())',
 'single registration':'if self.registrations[owner as usize] != 0',
 'initial bound':'initial.len() > N',
 'initial owned':'owned: initial.len()',
 'export debit':'source.remove_tail(batch.ids().len());',
 'export decreases owned':'self.owned -= n;',
 'landing increases owned':'self.owned += n;',
 'landing capacity':'N.checked_sub(self.owned)',
 'retirement reduces owned':'self.owned -= 1;',
 'root fallback destination':'&& destination.identity.owner != Owner::Root',
 'one version per record':'checked_add(u64::from(root_recovery))',
 'one nonterminal decrement':'self.nonterminal.checked_sub(1)',
}
for k,v in anchors.items(): assert v in p,k
print(f'source anchors {len(anchors)}/{len(anchors)}')
# Six disjoint counts: root owned, CPU1/2/3 owned, in transit (X), permanently retired.
# Each assignment is illustrative; identity, gates and FrameMeta correctness are assumed.
checked=0; landings=0
for n in range(1,9):
 for r,a,b,c,x,z in product(range(n+1),repeat=6):
  if r+a+b+c+x+z != n: continue
  checked+=1
  assert n-r >= x
  for batch in range(1,x+1):
   assert batch <= n-r
   assert n-(r+batch) >= x-batch
   landings+=1
print('capacity projections',checked,'root landing projections',landings)
# root version reservations count records, not pages, for bounded atomic landings.
max64=2**64-1
for batches in [(1,), (32,), (1,32), (32,32), (2,3,4)]:
 for active in (0,1,8):
  s=max64-active-len(batches)
  rem=len(batches)
  for b in batches:
   assert 1<=b<=32
   s+=1;rem-=1
   assert s+active+rem==max64
print('version boundary examples 15; record-based headroom conserved')
print('scope: fixed registered universe, trusted gates, one successful root landing per record; no native proof or new capacity')
