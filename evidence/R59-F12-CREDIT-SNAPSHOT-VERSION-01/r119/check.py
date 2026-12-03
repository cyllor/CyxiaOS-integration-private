from pathlib import Path
from itertools import product
import sys
base = Path(sys.argv[1])
q = (base/'crates/kernel-core/src/v0301_candidate/quota.rs').read_text().split('#[cfg(test)]', 1)[0]
v = (base/'kernel/src/arch/aarch64/production/signed_business/task_vm.rs').read_text()
s = (base/'kernel/src/arch/aarch64/production/signed_business/task_services.rs').read_text()
t = (base/'crates/kernel-core/tests/v0301_iteration_01.rs').read_text()
def section(src, start, end):
    return src.split(start,1)[1].split(end,1)[0]
reserve = section(v,'pub(super) fn reserve(','pub(super) fn map(')
fault = section(v,'pub(super) fn fault(','pub(super) fn retire(')
map_owned = section(v,'pub(super) fn map(','pub(super) fn unmap(')
unmap = section(v,'pub(super) fn advance_unmap(','fn drop_page(')
prepare = section(q,'pub fn prepare_with','fn check_page_pool')
paired = section(q,'pub fn reserve_page','pub fn admit_page_with_credit')
ref_test = section(t,'fn shared_page_reference_only_consumes_subject_allowance','fn version_capture_retries_once_and_ignores_unrelated_shards')
anchors = [(reserve,'let reserved = self.active_pages();'),(reserve,'self.reserve_receipt(reserved + pages)?;'),(reserve,'if flags == 1'),(reserve,'reserve_batch_after::<MAX_PAGES>'),(reserve,'[PageState::default(); MAX_PAGES]'),(fault,'if let Some(frame) = state.reserved'),(fault,'reserve_batch_after::<1>'),(fault,'commit_frame(ledger, frame)'),(fault,'state.reserved = None;'),(map_owned,'self.owned[n].unwrap()'),(map_owned,'Reference::Mapping'),(unmap,'transitions\n                            .verify_invalid'),(unmap,'if !mapping.owned'),(unmap,'region.present &= !(1 << i);'),(prepare,'if quota == 0'),(paired,'self.prepare_with(slot, group, group_generation, 1, 1'),(ref_test,'ledger.prepare(0, 0, 1, 0, 1)'),(ref_test,'ledger.rollback(r)'),(s,'VM_ADMISSION.try_admit(epoch)')]
for src, needle in anchors:
    assert needle in src, needle
assert all(x not in v and x not in s for x in ('LocalQuota','PageAdmission','reserve_page(', 'admit_page_with_credit('))
print('source anchors 19/19; no candidate quota call in the two VM owner files')
# Conditional arithmetic only: existing P is a real paired commitment, not an ordinary VA reservation.
n = 0
for free, reserved, active, unknown in product(range(5), repeat=4):
    if reserved == 0:
        continue
    before = (free,reserved,active,unknown)
    after = (free,reserved-1,active+1,unknown)
    assert sum(before) == sum(after) and before[0] == after[0]
    n += 1
print('P-to-A precommitted conversion cases:', n, '; no new free debit')
print('shared mapping of already-owned frame: delta physical free=0; new authorized reference allowance debit=1 if not prepaid')
print('default VA reservation is not proof of a physical commitment; preserve distinct VA and mapping allowance semantics')
print('scope: source projection and arithmetic only; no Rust, physical proof, native fault run, or new authorization')
