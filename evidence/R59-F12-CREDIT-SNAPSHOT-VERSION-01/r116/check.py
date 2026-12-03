"""Read-only source anchors and conditional observation projections; not Rust or MODEL_CHECK."""
from pathlib import Path
import sys
base = Path(sys.argv[1]) / 'crates/kernel-core/src/v0301_candidate'
p = (base / 'page_transfer.rs').read_text()
q = (base / 'quota.rs').read_text()
v = (base / 'versions.rs').read_text()
def section(s, a, b):
    i = s.index(a)
    return s[i:s.index(b, i + len(a))]
reserve = section(p, '    pub fn reserve(', '    pub fn reclaim(')
reclaim = section(p, '    pub fn reclaim(', '    fn can_append(')
root_gen = section(p, '    pub fn generation(&self)', '    pub fn owner(')
combined = v[v.index('pub fn capture_combined'):]
revalidate = section(v, 'impl<T: Copy> CombinedSnapshot', 'pub fn capture_combined')
rollback = section(q, '    pub fn rollback(', '    pub fn complete_after_proof(')
complete = section(q, '    pub fn complete_after_proof(', '// Test-only fixture.')
paired = section(q, '    pub fn reclaim_admission', '    fn check_page_reservation(')
release = section(q, '    fn release(', '    pub fn rollback(')
checks = [
    'self.sequence = sequence;' in reserve,
    'self.free = slot;' in reserve,
    'Custody' not in reserve,
    'self.sequence = sequence;' in reclaim,
    'self.owned -= 1;' in reclaim,
    'Custody' not in reclaim,
    'self.generation' in root_gen,
    'root_version: impl FnMut() -> Result<u64, Error>' in combined,
    'root: u64' in revalidate,
    'if root != self.root' in revalidate,
    'self.release(token.slot, s, f, u, version);' in rollback,
    'self.release(token.slot, s, f, u, version);' in complete,
    'credits.release(' in paired,
    paired.index('credits.plan_version') < paired.index('self.reclaim_page') if 'credits.plan_version' in paired else paired.index('.plan_version') < paired.index('self.reclaim_page'),
    'self.physical_limit -= 1;' in release,
    'fn unused_final_generation_rollback()' in q,
]
assert all(checks), checks
print(f'source anchors {sum(checks)}/{len(checks)}')
# Assume a reader supplies only Custody::generation as its root callback,
# and relevant business-shard tuples remain unchanged. These are abstract
# projections of the actual writes above, not executed kernel transitions.
old = (7, 11, 2, 2)  # root semantic, root inventory seq, owned, free
reserved = (7, 12, 2, 1)
reclaimed = (7, 13, 2, 2)
retired = (7, 13, 1, 1)
for name, state in [('reserve', reserved), ('ordinary reclaim', reclaimed), ('last-generation reclaim', retired)]:
    assert state[0] == old[0] and state[1] != old[1]
    print(f'{name}: scalar root equal; exact inventory seq differs; owned/free={state[2:]}')
assert retired[2] != old[2]
# The optional root-retirement contract must cover all three call sites,
# including unused rollback; failure and replay consume no retirement debt.
MAX = (1 << 64) - 1
for path in ('unused rollback', 'proved completion', 'paired reclaim'):
    g, debt = MAX - 1, 1
    assert g + debt == MAX and g + 1 + (debt - 1) == MAX
    assert g + 1 + debt > MAX
    print(f'{path}: one pre-reserved root step fits; optional increment does not')
print('scope: candidate-only source projections; root callback may carry another protected authority; no native defect or physical proof claimed')
