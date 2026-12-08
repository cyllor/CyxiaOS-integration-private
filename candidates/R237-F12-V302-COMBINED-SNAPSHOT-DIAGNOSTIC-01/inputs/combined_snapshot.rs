use cyxia_contracts::{MemoryRegion, PhysAddr, RegionKind};
use cyxia_kernel_core::{
    control_plane::Error as QError,
    frame_meta_v0199::{COUNT, FrameMeta, Ledger, PAGE, POOL_BYTES, RAM_BYTES, TABLE_BYTES},
    v0301_candidate::{page_transfer::Custody, pages::Owner, quota::GroupDelegation, versions},
};
const START: u32 = (90 * 1024 * 1024 / PAGE) as u32;
const IDS: [u32; 4] = [START, START + 1, START + 2, START + 3];
fn region(start: u64, len: u64, kind: RegionKind) -> MemoryRegion {
    MemoryRegion { start: PhysAddr(start), len, kind }
}
#[test]
fn combined_snapshot_credit_only_mutation() {
    let mut rows = vec![FrameMeta::ZERO; COUNT];
    let ledger = Ledger::initialize(
        &mut rows, region(0, RAM_BYTES, RegionKind::Ram),
        [region(0, 64 * 1024 * 1024, RegionKind::Reserved),
         region(64 * 1024 * 1024, TABLE_BYTES as u64, RegionKind::Reserved),
         region(74 * 1024 * 1024, POOL_BYTES, RegionKind::Reserved),
         region(82 * 1024 * 1024, POOL_BYTES, RegionKind::Reserved)], &[]).unwrap();
    let mut book = Custody::<4>::new(1).unwrap();
    let mut root = book.register::<8>(&ledger, Owner::Root, 1, &IDS).unwrap();
    let mut cpu = book.register::<8>(&ledger, Owner::Cpu1, 1, &[]).unwrap();
    let batch = root.tail(2).unwrap();
    book.export(&ledger, 1, &mut root, cpu.identity(), batch).unwrap();
    book.import(&ledger, 1, &mut cpu).unwrap();
    book.bind_group_quota(0, 1, 4, 4).unwrap();
    let (_pages, mut credits) = book.register_shard_quotas(&cpu, 3,
        &[GroupDelegation { group: 0, generation: 1, pages: 2, credits: 2 }]).unwrap();
    let root_before = book.generation();
    let page_before = cpu.sequence();
    let page_free = cpu.free();
    assert_eq!(credits.physical_free(), 2);
    assert_eq!(credits.group_free(0, 1), Ok(2));
    let page_only = versions::capture(1, || Ok(book.generation()),
        |_| Ok((cpu.sequence(), cpu.free())), |_| Ok(cpu.sequence())).unwrap();
    // Deliberately adapt the legacy page-version-only interface to combined facts.
    // This is a diagnostic adapter, NOT a claimed production publication path.
    let combined = versions::capture(1, || Ok(book.generation()),
        |_| Ok((cpu.sequence(), (cpu.free(), credits.physical_free(),
            credits.group_free(0, 1)?))), |_| Ok(cpu.sequence())).unwrap();
    let token = credits.prepare(0, 0, 1, 1, 1).unwrap();
    credits.activate(token).unwrap();
    credits.mark_unknown(token).unwrap();
    assert_eq!(credits.rollback(token), Err(QError::Busy));
    assert_eq!((book.generation(), cpu.sequence(), cpu.free()),
        (root_before, page_before, page_free));
    assert_eq!(credits.physical_free(), 1);
    assert_eq!(credits.group_free(0, 1), Ok(1));
    assert_eq!(page_only.revalidate(book.generation(), [cpu.sequence(), 0, 0]), Ok(()));
    let observed = combined.revalidate(book.generation(), [cpu.sequence(), 0, 0]);
    println!("COMBINED_SNAPSHOT old={:?} current=({}, {}, {:?}) revalidate={:?}",
        combined.shard(0), cpu.free(), credits.physical_free(), credits.group_free(0, 1), observed);
    // A combined observation must not validate after a related fact changed.
    // RED here isolates insufficiency of the legacy adapter, not a native fault.
    // No external I/O occurs and no success proof or UNKNOWN reclaim is fabricated.
    assert_eq!(observed, Err(QError::Stale), "legacy adapter omits credit version");
}
