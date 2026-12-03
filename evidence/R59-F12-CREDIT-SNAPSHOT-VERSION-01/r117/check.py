from pathlib import Path
import sys
from itertools import product

root = Path(sys.argv[1])
base = root / 'crates/kernel-core/src/v0301_candidate'
q = (base / 'quota.rs').read_text()
c = (base / 'capability.rs').read_text()
p = (base / 'page_transfer.rs').read_text()
anchors = [
    ('quota.rs', q, 'group.pages -= grant.pages;'),
    ('quota.rs', q, 'group.credits -= grant.credits;'),
    ('quota.rs', q, 'if group.generation != 0 {'),
    ('quota.rs', q, 'if self.quota_table != 0 {'),
    ('quota.rs', q, 'g.limit == amount'),
    ('quota.rs', q, 'let group = authority.owner_group() as usize;'),
    ('quota.rs', q, 'pub group_generation: u64,'),
    ('quota.rs', q, 'group.generation != generation'),
    ('capability.rs', c, 'record.owner_group != scope.owner_group'),
    ('page_transfer.rs', p, 'self.quotas.bind_group(GroupDelegation {'),
]
for name, src, needle in anchors:
    assert needle in src, (name, needle)
    print(f'{name}:{src[:src.index(needle)].count(chr(10))+1}: anchor matched')
scope = c.split('pub struct AdmissionScope {', 1)[1].split('}', 1)[0]
assert 'owner_group: u32' in scope and 'group_generation' not in scope
root_group = q.split('struct GroupQuota {', 1)[1].split('}', 1)[0]
assert 'generation: u64' in root_group and 'pages: u32' in root_group and 'credits: u32' in root_group
print('12 source assertions matched; exact unpatched baseline only')
# Conditional projection: root undistributed U, shard totals, occupied units.
# A new hard cap needs an exact view of all non-reclaimable obligations.
examples = [(2, 4, 2), (2, 8, 7)]
for u, delegated, held in examples:
    hard = u + delegated
    target = 5
    assert 0 <= held <= delegated
    print(f'root_U={u}, delegated={delegated}, hard={hard}, held={held}, target={target}, shrink_possible={held <= target <= hard}')
# Abstract bounded arithmetic, not implementation execution: X is retained
# until reliable settlement; only U_root and U_i may be used to shrink.
cases = 0
for ur, ui, reserved, active, unknown, transit in product(range(4), repeat=6):
    hard = ur + ui + reserved + active + unknown + transit
    floor = reserved + active + unknown + transit
    for target in range(hard+1):
        reduction = hard - target
        assert (reduction <= ur + ui) == (target >= floor)
        cases += 1
print(f'{cases} conditional shrink arithmetic checks; UNKNOWN and unresolved X excluded from reclaimable U')
print('group generation: separate request field checked against LocalQuota; AdmissionScope has group index, not group generation; protected caller must resolve current subject/group identity')
print('No source mutation, no R71 patch replay, no Rust/native/model proof, no production defect claimed.')
