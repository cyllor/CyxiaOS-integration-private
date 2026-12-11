//! Candidate boundary characterization, not native security acceptance.
use cyxia_posix::futex::{FutexDomain, Key, WakeCause};
use cyxia_posix::Errno;
const A: Key = Key::Private { space: 1, addr: 0x1000 };
const B: Key = Key::Private { space: 1, addr: 0x2000 };

#[test]
fn delayed_numeric_exit_after_tid_reuse() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d.map_private(1, 0x1000, 10).unwrap();
    d.set_tid_address(10, A).unwrap();
    assert!(d.thread_exit(10).unwrap().tid_cleared);
    assert_eq!(d.thread_exit(10), Err(Errno::Srch));
    d.register_thread(10, 2).unwrap();
    d.map_private(1, 0x2000, 77).unwrap();
    d.set_tid_address(10, B).unwrap();
    let fresh = d.wait(B, 77, 20).unwrap();
    // The delayed caller has only the old numeric TID; the API has no epoch.
    let r = d.thread_exit(10);
    let word = d.read_word(B);
    let completion = d.take_completion(fresh);
    println!("numeric_exit result={r:?} word={word:?} completion={completion:?}");
    assert!(r.unwrap().tid_cleared);
    assert_eq!(word, Ok(0));
    assert_eq!(completion.unwrap().cause, WakeCause::Woken);
}

#[test]
fn delayed_numeric_migration_after_tid_reuse() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.thread_exit(10).unwrap();
    assert_eq!(d.migrate_thread(10, 3), Err(Errno::Srch));
    d.register_thread(10, 2).unwrap();
    assert_eq!(d.thread_cpu(10), Ok(2));
    let r = d.migrate_thread(10, 3);
    println!("numeric_migration result={r:?} cpu={:?}", d.thread_cpu(10));
    assert_eq!(r, Ok(()));
    assert_eq!(d.thread_cpu(10), Ok(3));
}

#[test]
fn unregistered_numeric_wait_then_register_same_tid() {
    let mut d = FutexDomain::new();
    d.map_private(1, 0x1000, 0).unwrap();
    assert_eq!(d.thread_cpu(10), Err(Errno::Srch));
    let t = d.wait(A, 0, 10).unwrap();
    assert_eq!(d.take_completion(t), Err(Errno::Again));
    d.register_thread(10, 2).unwrap();
    let r = d.thread_exit(10).unwrap();
    let completion = d.take_completion(t).unwrap();
    println!("unregistered_wait exit={r:?} completion={completion:?}");
    assert_eq!(r.waiters_completed, 1);
    assert_eq!(completion.cause, WakeCause::ThreadExited);
}

#[test]
fn old_ticket_control_across_tid_reuse() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.map_private(1, 0x1000, 0).unwrap();
    let old = d.wait(A, 0, 10).unwrap();
    assert_eq!(d.thread_exit(10).unwrap().waiters_completed, 1);
    d.register_thread(10, 2).unwrap();
    let fresh = d.wait(A, 0, 10).unwrap();
    assert_ne!(old, fresh);
    assert_eq!(d.take_completion(old).unwrap().cause, WakeCause::ThreadExited);
    assert_eq!(d.take_completion(old), Err(Errno::Inval));
    assert_eq!(d.take_completion(fresh), Err(Errno::Again));
    assert_eq!(d.wake(A, 1), Ok(1));
    assert_eq!(d.take_completion(fresh).unwrap().cause, WakeCause::Woken);
    println!("old_ticket isolated from fresh ticket");
}
