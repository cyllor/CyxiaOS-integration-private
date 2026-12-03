#!/usr/bin/env python3
"""F12 R115 read-only diagnostic; run against the R71-applied tree.
Proposed credit-only root retirement budget, not a production implementation.
"""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
q = (root / 'crates/kernel-core/src/v0301_candidate/quota.rs').read_text()
p = (root / 'crates/kernel-core/src/v0301_candidate/page_transfer.rs').read_text()
v = (root / 'crates/kernel-core/src/v0301_candidate/versions.rs').read_text()
q0 = q.split('#[cfg(test)]', 1)[0]
checks = [
    (q0, 'self.credit_slots & slots != 0'),
    (q0, 'self.credit_slots |= slots;'),
    (q0, 'self.completion_slots & (1 << slot) == 0'),
    (q0, 'self.owner.resource == Resource::Credit && s.generation == u64::MAX'),
    (q0, 'self.physical_limit -= 1;'),
    (q0, 'generation: s.generation,'),
    (p, '.filter(|&n| usize::from(n) <= 3 * R)'),
    (p, 'if u64::MAX - generation < u64::from(due)'),
    (v, 'if let Some((version, _)) = entry'),
    (v, 'if Some(*version) != shards[index]'),
]
assert all(s in t for t, s in checks)
slots = int(re.search(r'const SLOTS: usize = (\d+);', q)[1])
records = int(re.search(r'const RECORD_MAX: usize = (\d+);', p)[1])
assert (slots, records) == (64, 64)
print(f'source anchors {len(checks)}/{len(checks)}; ordinary slots={slots}; transfer records={records}')
# A proposed root version obligation for each globally unique ordinary slot
# that can still permanently retire. No actual root reservation exists yet.
# Do not count a delegated slot again on migration or reuse.
M = 2**64 - 1
D = 3 * records
B = slots
assert D + B == 256
for remaining in (1, B):
    for debt in (0, D):
        version = M - debt - remaining
        assert version + debt + remaining == M
        assert version + 1 + debt + (remaining - 1) == M
        assert version + 1 + debt + remaining > M
print(f'conditional root credit-retirement budget: transfer <= {D}, credit <= {B}, combined <= {D+B}')
print('at exact headroom: one retirement fits; unrelated root increment does not')
# Ordinary local progression is intentionally independent across shards.
# A global aggregate instead requires every contributing shard (or a root
# semantic version that covers the change). Reflect the revalidation loop.
for mask in range(1, 8):
    for changed in range(3):
        old = (10, 10, 10)
        now = tuple(x + (i == changed) for i, x in enumerate(old))
        valid = all(old[i] == now[i] for i in range(3) if mask & (1 << i))
        assert valid == (mask & (1 << changed) == 0)
print('all 7 nonempty masks x 3 changed shards: omitted shard does not invalidate; full mask does')
print('scope: conditional arithmetic and source anchors only; no native proof, no ABI/schema or budget change')
