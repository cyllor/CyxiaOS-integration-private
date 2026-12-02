#!/usr/bin/env python3
"""Read-only source/feature audit, not a compiler reachability or hardware proof."""
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

root = Path(sys.argv[1]).resolve()
base = '3fded1db5fb53bc4354e10b0523ee93555687320'
expected_tree = '97fd70176afa086e6d7df99ce331e5127b5fc637'

def git(*args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

assert git('write-tree') == expected_tree
assert not git('diff', '--name-only')
ledger_path = 'docs/implementation/v0301-parallel-work.json'
ledger = json.loads((root / ledger_path).read_text())
assert git('hash-object', ledger_path) == '2bd1ee6c4e57615252b4f6f0a0d9238a7f22bc4b'
pkgs = {p['package_id']: p for p in ledger['packages']}
hal = pkgs['R59-HAL-D15-UART-FRAME-ORDER-01']
svc = pkgs['R11-SVC-01']
assert hal['state'] == svc['state'] == 'ASSIGNED_CANDIDATE_ONLY'
assert pkgs['R82-HAL-FDT-STATUS-RESERVATION-01']['state'] == 'INTEGRATED_CANDIDATE_ONLY'
for path, expected in hal['delivery']['observed_base_blobs'].items():
    assert git('hash-object', path) == expected
for path, expected in svc['delivery']['r86_preimages'].items():
    assert git('hash-object', path) == expected

features = tomllib.loads((root / 'kernel/Cargo.toml').read_text())['features']

def closure(initial):
    seen = set()
    stack = list(initial)
    while stack:
        f = stack.pop()
        if f in seen:
            continue
        seen.add(f)
        stack.extend(features.get(f, []))
    return sorted(seen)

profiles = {name: closure([name]) for name in ['v020-production-signed-resident', 'v0199-epoch-disk-selftest', 'unified-runtime']}
assert 'unified-runtime' not in profiles['v020-production-signed-resident']
assert 'v0199-epoch-disk-selftest' not in profiles['v020-production-signed-resident']
assert 'dep:cyxia-cluster-transport' in profiles['unified-runtime']
assert 'dep:cyxia-peer-billing' in profiles['unified-runtime']
assert 'cyxia-prototype/legacy-cluster' in profiles['unified-runtime']

checks = [
    ('kernel/Cargo.toml', r'^v020-production-signed-resident\s*=', 'signed_profile'),
    ('kernel/build/startup_catalog.rs', r'cargo:rustc-cfg=cyxia_signed_resident', 'signed_cfg'),
    ('kernel/src/arch/aarch64/production.rs', r'signed_resident::run\(info\)', 'signed_entry'),
    ('kernel/src/arch/aarch64/production/resident.rs', r'const TX_BYTES_PER_TURN: usize = 64;', 'fixed_tx_limit'),
    ('kernel/src/arch/aarch64/production/resident.rs', r'\.drain\(uart, TX_BYTES_PER_TURN\)', 'fixed_tx_drain'),
    ('kernel/src/arch/aarch64/production/signed_resident.rs', r'resident::drain_console\(&mut uart, pending\)', 'signed_roster_drain'),
    ('kernel/src/arch/aarch64/production/signed_resident.rs', r'resident::poll_console\(', 'signed_steady_drain'),
    ('kernel/src/arch/aarch64/production/signed_resident.rs', r'fn fence\(', 'fence_handoff'),
    ('kernel/src/arch/aarch64/production/signed_control/native.rs', r'const DOMAIN: u16 = 1;', 'signed_native_domain'),
    ('kernel/src/arch/aarch64/production/signed_control/native.rs', r'let target = signed_d01::target\(boot_epoch\)', 'signed_target_registration'),
    ('kernel/src/arch/aarch64/production/signed_control/native.rs', r'state\.desired\.register_target\(binding\(target\)', 'signed_desired_binding'),
    ('kernel/src/arch/aarch64/production/signed_control/native/apply.rs', r'signed_d01::apply\(', 'signed_effect_executor'),
    ('kernel/src/arch/aarch64/production/signed_control/native/apply.rs', r'signed_d01::verify_applied\(', 'signed_effect_verify'),
    ('crates/kernel-core/src/control_plane/d15_owner_v0199.rs', r'pub const BASELINE: u16 = 8;', 'existing_d15_baseline'),
    ('crates/kernel-core/src/control_plane/d15_owner_v0199.rs', r'const RETRY: u64 = 100_000;', 'existing_d15_retry_ns'),
    ('crates/kernel-core/src/control_plane/action_schema_v2.rs', r'Self::ConsolePump\(v\) => matches!\(v, 1 \| 8 \| 32 \| 64\)', 'existing_schema'),
    ('kernel/src/arch/aarch64/smp.rs', r'#\[path = "v0199_d15_fixture.rs"\]', 'fixture_module'),
    ('kernel/src/arch/aarch64/v0199_epoch_disk.rs', r'super::v0199_d15_fixture::run\(', 'fixture_entry'),
    ('kernel/src/arch/aarch64/v0199_d15_fixture.rs', r'owner\.pump\(tx, clock\)', 'fixture_pump'),
    ('kernel/src/arch/aarch64/console.rs', r'if domain_services::console_ready\(\)', 'legacy_output_branch'),
    ('kernel/src/composition/aarch64.rs', r'^mod domain_services;', 'legacy_services_module'),
    ('kernel/src/runtime/services/domain_services.rs', r'^fn pump_console\(', 'legacy_pump'),
]
anchors = []
for path, pattern, tag in checks:
    data = (root / path).read_bytes()
    rows = [i for i, s in enumerate(data.decode().splitlines(), 1) if re.search(pattern, s)]
    assert rows, (path, pattern)
    anchors.append({'tag': tag, 'path': path, 'lines': rows, 'git_blob': git('hash-object', path), 'sha256': hashlib.sha256(data).hexdigest()})
# Check the neighboring cfgs, not just the existence of a function name.
smp = (root / 'kernel/src/arch/aarch64/smp.rs').read_text()
assert '#[cfg(feature = "v0199-epoch-disk-selftest")]\n#[path = "v0199_d15_fixture.rs"]\nmod v0199_d15_fixture;' in smp
comp = (root / 'kernel/src/composition/aarch64.rs').read_text()
assert re.search(r'#\[cfg\(feature = "unified-runtime"\)\]\s*#\[path = "[^"]+domain_services.rs"\]\s*mod domain_services;', comp)
# Explicit owner references in signed production subtree, not a complete reachability proof.
production = root / 'kernel/src/arch/aarch64/production'
patterns = ['d15_owner_v0199', 'enqueue_v0199', 'ConsolePump', 'ConsoleBatch']
refs = {name: [] for name in patterns}
for path in sorted(production.rglob('*.rs')):
    for i, line in enumerate(path.read_text().splitlines(), 1):
        for name in patterns:
            if name in line:
                refs[name].append([str(path.relative_to(root)), i])
assert all(not entries for entries in refs.values()), refs
main_file = 'kernel/src/arch/aarch64/production/signed_control/native.rs'
svc_file = 'kernel/src/arch/aarch64/production/signed_resident.rs'
assert main_file in ledger['main_reserved'] and svc_file in svc['file_whitelist']
assert main_file not in hal['file_whitelist'] and svc_file not in hal['file_whitelist']
report = {
    'diagnostic_id': 'R87-HAL-D15-OWNER-ROUTE-READONLY-01',
    'package_id': hal['package_id'],
    'repository': ledger['repository'], 'base_sha': base, 'source_tree': expected_tree,
    'design_commit': ledger['design_commit'],
    'design_refs': ['F01 main 8.15/D15, 13.13-13.13.1', 'F11 A05/A16/H05', 'F15 A05/A16/H05'],
    'ledger_blob': git('hash-object', ledger_path),
    'ledger_packages': len(pkgs), 'dag_edges': len(ledger['dependency_dag']),
    'hal_whitelist': hal['file_whitelist'],
    'service_shared_file': {'path': svc_file, 'blob': git('hash-object', svc_file), 'owner': svc['package_id']},
    'main_shared_file': {'path': main_file, 'blob': git('hash-object', main_file), 'owner': 'MAIN'},
    'profile_feature_closures': profiles, 'anchors': anchors,
    'explicit_production_owner_references': refs,
    'result': 'STATIC_SOURCE_DIAGNOSIS_ONLY',
    'findings': [
        'Signed resident roster and steady-state console use resident drain with fixed 64-byte per-turn cap. This source path does not consume a D15 selected parameter; no active D15 grant is inferred.',
        'The inspected signed native control target setup and apply/verify path are D01-specific. Existing D15 owner invocation is in the separately gated epoch-disk fixture.',
        'The legacy unified-runtime service pump route depends on cluster transport/peer billing/legacy-cluster. It cannot be enabled as a shortcut for the required single-node production route.',
        'Main must coordinate signed native target binding, existing service lifecycle cold-start owner, and the HAL ordinary output owner before a combined D15 production candidate. Preserve existing independent emergency owner and protected audit.'
    ],
    'not_run': ['compiler-based reachability', 'new Rust tests', 'native signed guest', 'x86 boot', 'physical hardware'],
    'formal_closed': 0, 'production_changes': 0,
}
print(json.dumps(report, indent=2, sort_keys=True))
