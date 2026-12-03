"""Read-only review of PREPARE/PUBLISH version evidence; not an executable kernel model."""
from pathlib import Path
from itertools import product
import sys

root = Path(sys.argv[1])
paths = {
    'versions': 'crates/kernel-core/src/v0301_candidate/versions.rs',
    'snapshot': 'crates/kernel-core/src/control_plane/snapshot_store_v3.rs',
    'scope': 'crates/kernel-core/src/control_plane/registered_gate_v3.rs',
    'native': 'kernel/src/arch/aarch64/production/signed_control/native.rs',
    'desired': 'crates/kernel-core/src/control_plane/desired_plan_v0199.rs',
}
s = {k: (root / p).read_text() for k, p in paths.items()}
anchors = [
    ('versions', 'stable &= shard_version(i)? == *seq;'),
    ('versions', 'if *seq != shards[index] {'),
    ('snapshot', 'struct CaptureStamp {'),
    ('snapshot', 'struct Row {'),
    ('snapshot', 'pub fn frozen_for_owner('),
    ('scope', 'pub struct TrustedRegistrationScope {'),
    ('native', 'struct Sample {'),
    ('native', 'struct Plan {'),
    ('native', 'stage: Stage::Prepared,'),
    ('native', 'action_count: 1,'),
    ('native', '|| !sample.matches(setup.observe(now).map_err(rpc_error)?)'),
    ('desired', 'verify_all(&stage[..count])?;'),
]
for k, a in anchors:
    assert a in s[k], (k, a)
    print(f'{k}:{s[k][:s[k].index(a)].count(chr(10))+1}: {a}')
for k, start, end in [('snapshot', 'struct Row {', '/// An observed'), ('scope', 'pub struct TrustedRegistrationScope {', '/// One frozen'), ('native', 'struct Sample {', 'struct PreparedSample {'), ('native', 'struct Plan {', '#[derive(Clone, Copy)]\nstruct Terminal')]:
    block = s[k].split(start, 1)[1].split(end, 1)[0]
    assert 'ShardVersion' not in block and 'CombinedSnapshot' not in block and 'shard_seq' not in block
print(f'anchors={len(anchors)}; four inspected records lack a named F12 shard-version binding')

# Conditional example: monotonic versions, same registered owner, two own
# semantic PREPARE mutations on a related shard. Foreign progress on that
# shard is not licensed by the original decision. This is arithmetic only.
cases = 0
unsafe_refresh = 0
for before, between, after, unrelated in product(range(2), repeat=4):
    captured = 10
    first = captured + before + 1
    second = first + between + 1
    live = second + after
    original_check = live == captured
    blanket_refresh = True  # blindly treating live as the replacement evidence
    exact_chain = (first == captured + 1 and second == first + 1 and live == second)
    assert not original_check
    assert exact_chain == (before == between == after == 0)
    assert unrelated in (0, 1)  # intentionally outside dependency mask
    cases += 1
    unsafe_refresh += int(blanket_refresh and not exact_chain)
print(f'conditional cases={cases}; naive refresh would accept {unsafe_refresh} cases with foreign related-shard progress')
print('No new quota grant; no kernel execution; exact-chain check is necessary only, not a sufficient publication proof.')
