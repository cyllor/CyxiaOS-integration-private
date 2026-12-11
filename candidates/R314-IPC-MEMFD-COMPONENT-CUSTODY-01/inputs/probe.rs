use cyxia_contracts::{Generation, PageCount, TaskId};
use cyxia_kernel_core::grants::{AuthorizedGrantRequest, BoundedGrantLedger, GrantError, Owner, ReleaseReceipt};
use cyxia_posix::shared_memory::{Backings, Batch, PAGE_SIZE};

fn owner(n: u32) -> Owner {
    Owner { task: TaskId::new(n).unwrap(), generation: Generation::new(1).unwrap() }
}
fn main() {
    let a = owner(1);
    let b = owner(2);
    // Only host metadata: synthetic trusted admission/revoke evidence, no real PTEs.
    let request = |o, n| unsafe { AuthorizedGrantRequest::bootstrap(o, PageCount(n)) };
    let mut backing = Backings::new();
    let mut batch = Batch::new();
    backing.set_boot_limits(2, 2).unwrap();
    let mut ledger = BoundedGrantLedger::<2>::new(PageCount(2));
    let h = backing.create(false).unwrap();
    let grant = ledger.commit(request(a, 2)).unwrap();
    backing.resize(h, 2 * PAGE_SIZE, &mut batch).unwrap();
    let slots: Vec<_> = batch.iter().collect();
    let ids: Vec<_> = slots.iter().map(|_| ledger.redeem(grant, a, PageCount(1)).unwrap()).collect();
    assert_eq!(ledger.commit(request(b, 1)), Err(GrantError::Capacity));
    backing.hold_mapping(h, 0, PAGE_SIZE, false).unwrap();
    assert!(!backing.close_description(h, &mut batch).unwrap());
    assert_eq!(batch.count(), 0);
    assert_eq!(ledger.snapshot().free, 0);
    assert!(backing.drop_mapping(h, false, &mut batch).unwrap());
    assert_eq!(batch.iter().collect::<Vec<_>>(), slots);
    for id in &ids {
        ledger.release_completed(unsafe { ReleaseReceipt::after_revoke(*id, a, PageCount(1)) }).unwrap();
    }
    assert_eq!(ledger.snapshot().free, 2);
    assert_eq!(backing.free_pages(), 2);
    let next = backing.create(false).unwrap();
    assert_ne!(h, next);
    assert!(backing.close_description(h, &mut batch).is_err());
    assert_eq!(ledger.release_completed(unsafe { ReleaseReceipt::after_revoke(ids[0], a, PageCount(1)) }), Err(GrantError::Stale));
    println!("LEGAL_FULL_CAPACITY_ALIAS_CLOSE_RELEASE_STALE PASS");

    // Inject a wrong owner deliberately at the component boundary. This is not
    // a reachable Store state claim and does not execute Store::release_batch.
    let mut backing = Backings::new();
    let mut ledger = BoundedGrantLedger::<3>::new(PageCount(3));
    backing.set_boot_limits(3, 2).unwrap();
    let h = backing.create(false).unwrap();
    let grant = ledger.commit(request(a, 2)).unwrap();
    backing.resize(h, 2 * PAGE_SIZE, &mut batch).unwrap();
    let slots: Vec<_> = batch.iter().collect();
    let ids: Vec<_> = slots.iter().map(|_| ledger.redeem(grant, a, PageCount(1)).unwrap()).collect();
    assert!(backing.close_description(h, &mut batch).unwrap());
    let before = ledger.snapshot();
    assert_eq!(ledger.release_completed(unsafe { ReleaseReceipt::after_revoke(ids[0], b, PageCount(1)) }), Err(GrantError::Invalid));
    assert_eq!(ledger.snapshot(), before);
    assert_eq!(backing.free_pages(), 3);
    assert_eq!(ledger.snapshot().free, 1);
    let new = backing.create(false).unwrap();
    let new_grant = ledger.commit(request(b, 1)).unwrap();
    backing.resize(new, PAGE_SIZE, &mut batch).unwrap();
    assert_eq!(batch.iter().collect::<Vec<_>>(), vec![slots[0]]);
    let new_id = ledger.redeem(new_grant, b, PageCount(1)).unwrap();
    assert_ne!(new_id, ids[0]);
    println!("INJECTED_OWNER_MISMATCH_METADATA_SLOT_RESELECTED old_slot={} new_slot={} ledger_used={}", slots[0], backing.page(new, 0).unwrap(), ledger.snapshot().in_use);
    // The fixture retains old IDs independently for cleanup, unlike a lost token.
    for id in ids { ledger.release_completed(unsafe { ReleaseReceipt::after_revoke(id, a, PageCount(1)) }).unwrap(); }
    assert!(backing.close_description(new, &mut batch).unwrap());
    ledger.release_completed(unsafe { ReleaseReceipt::after_revoke(new_id, b, PageCount(1)) }).unwrap();
    assert_eq!(ledger.snapshot().free, 3);
    assert_eq!(backing.free_pages(), 3);
    println!("INJECTED_CONDITIONAL_BOUNDARY_OBSERVED_NOT_PRODUCT_FAIL");
}
