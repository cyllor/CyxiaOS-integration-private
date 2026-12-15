
fn r404_frozen_zero_commitment() -> (BackgroundBudgets, OptionalStatus, u64) {
    let mut b = BackgroundBudgets::new();
    let snapshot = WINDOW_NS / 2;
    let expiry = snapshot + POLICY_NS;
    b.register(key(), 400, 0, 0).unwrap();
    b.install(key(), 400, PolicyStamp::new(1, snapshot, snapshot).unwrap(), snapshot).unwrap();
    let d = b.reserve(key(), 20_000_000, expiry - 40_000_000).unwrap();
    b.complete(d, 20_000_000, expiry - 10_000_000).unwrap();
    let before = b.current_status(key(), expiry).unwrap();
    assert!(before.freeze_admission);
    assert_eq!(before.committed_milli, 0);
    assert_eq!(before.spent_ns, 20_000_000);
    assert_eq!(before.reserved_ns, 0);
    (b, before, expiry)
}
#[test]
fn r404_frozen_zero_commitment_rejects_fresh_optional_debit() {
    let (mut b, before, expiry) = r404_frozen_zero_commitment();
    let result = b.reserve(key(), 1, expiry);
    println!("before={before:?}; reserve={result:?}; after={:?}", b.status(key()));
    assert!(result.is_err(), "fresh OPTIONAL debit must be denied during frozen admission with zero commitment");
}
#[test]
fn r404_frozen_zero_commitment_preserves_accounting() {
    let (mut b, before, expiry) = r404_frozen_zero_commitment();
    let result = b.reserve(key(), 1, expiry);
    println!("before={before:?}; reserve={result:?}; after={:?}", b.status(key()));
    assert_eq!(b.status(key()).unwrap(), before, "denial must preserve spent/reserved/commitment");
}
