//! Read-only candidate diagnostics; not a production patch or formal verdict.
use cyxia_posix::futex::{FutexDomain, Key, WaitvEntry, WakeCause};

const A: Key = Key::Private { space: 1, addr: 0x1000 };
const B: Key = Key::Private { space: 1, addr: 0x2000 };

#[test]
fn old_clear_child_tid_must_not_mutate_replacement_mapping() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d.map_private(1, 0x1000, 10).unwrap();
    d.set_tid_address(10, A).unwrap();
    d.release_address(1, 0x1000).unwrap();
    d.map_private(1, 0x1000, 77).unwrap();
    let fresh = d.wait(A, 77, 20).unwrap();
    let report = d.thread_exit(10).unwrap();
    assert!(!report.tid_cleared);
    assert_eq!(d.read_word(A), Ok(77));
    assert_eq!(d.parked_on(A), 1);
    assert_eq!(d.take_completion(fresh), Err(cyxia_posix::Errno::Again));
}

#[test]
fn clear_child_tid_wake_reports_matching_waitv_index() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d.map_private(1, 0x1000, 0).unwrap();
    d.map_private(1, 0x2000, 10).unwrap();
    d.set_tid_address(10, B).unwrap();
    let t = d.waitv(&[WaitvEntry { key: A, expected: 0 }, WaitvEntry { key: B, expected: 10 }], 20).unwrap();
    d.thread_exit(10).unwrap();
    let completion = d.take_completion(t).unwrap();
    assert_eq!(completion.cause, WakeCause::Woken);
    assert_eq!(completion.waitv_index, 1);
}
