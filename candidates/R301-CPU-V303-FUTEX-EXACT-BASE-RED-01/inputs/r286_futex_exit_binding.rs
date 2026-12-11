//! Proposed isolated host diagnostics. NOT_RUN, not a production patch or formal verdict.
use cyxia_posix::futex::{FutexDomain, Key, ROBUST_LIST_HEAD_LEN};
use cyxia_posix::Errno;

const A: Key = Key::Private { space: 1, addr: 0x1000 };
const B: Key = Key::Private { space: 1, addr: 0x2000 };
const S: Key = Key::Shared { backing: 17, offset: 0x1000 };

fn domain() -> FutexDomain {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d
}

// This is stronger than the original same-slot ABA test: the generation
// counter is local to a node slot, so a different slot can have the same value.
#[test]
fn clear_tid_different_slot_same_numeric_generation_is_not_original() {
    let mut d = domain();
    d.map_private(1, 0x2000, 0).unwrap(); // slot 0, gen 1
    d.map_private(1, 0x1000, 10).unwrap(); // slot 1, gen 1
    d.release_address(1, 0x1000).unwrap();
    d.map_private(1, 0x1000, 10).unwrap(); // slot 1, gen 2
    let generation = d.node_generation(A).unwrap();
    d.set_tid_address(10, A).unwrap();
    d.release_address(1, 0x2000).unwrap();
    d.release_address(1, 0x1000).unwrap();
    d.map_private(1, 0x1000, 77).unwrap(); // slot 0, gen 2
    assert_eq!(d.node_generation(A), Some(generation));
    let fresh = d.wait(A, 77, 20).unwrap();
    let exit = d.thread_exit(10);
    println!("cross-slot exit={exit:?}");
    assert_eq!(d.read_word(A), Ok(77));
    assert_eq!(d.take_completion(fresh), Err(Errno::Again));
}

#[test]
fn robust_shared_backing_reuse_is_not_original_obligation() {
    let mut d = domain();
    d.map_shared(17, 0x1000, 10).unwrap();
    d.set_robust_list(10, 0xabc, ROBUST_LIST_HEAD_LEN).unwrap();
    d.robust_add(10, S).unwrap();
    d.release_backing(17, 0x1000).unwrap();
    d.map_shared(17, 0x1000, 10).unwrap();
    let fresh = d.wait(S, 10, 20).unwrap();
    let exit = d.thread_exit(10);
    println!("shared reuse exit={exit:?}");
    assert_eq!(d.read_word(S), Ok(10));
    assert_eq!(d.take_completion(fresh), Err(Errno::Again));
}

#[test]
fn unresolved_pending_must_not_capture_later_mapping() {
    let mut d = domain();
    d.set_robust_list(10, 0xabc, ROBUST_LIST_HEAD_LEN).unwrap();
    let registration = d.robust_set_pending(10, A);
    // Accept either an immediate Fault or a retained unresolved obligation;
    // the safety assertion is independent of the final errno policy.
    assert!(registration.is_ok() || registration == Err(Errno::Fault));
    d.map_private(1, 0x1000, 10).unwrap();
    let fresh = d.wait(A, 10, 20).unwrap();
    let exit = d.thread_exit(10);
    println!("unresolved pending registration={registration:?} exit={exit:?}");
    assert_eq!(d.read_word(A), Ok(10));
    assert_eq!(d.take_completion(fresh), Err(Errno::Again));
}

#[test]
fn partial_robust_exit_retry_must_not_rebind_processed_entry() {
    let mut d = domain();
    d.map_private(1, 0x1000, 10).unwrap();
    d.map_private(1, 0x2000, 10).unwrap();
    d.set_robust_list(10, 0xabc, ROBUST_LIST_HEAD_LEN).unwrap();
    d.robust_add(10, A).unwrap();
    d.robust_add(10, B).unwrap();
    d.release_address(1, 0x2000).unwrap();
    let first = d.thread_exit(10);
    // If the implementation can safely finish the first exit, there is no
    // retry obligation. If it cannot, the retry must not touch replacement A.
    if first.is_ok() {
        println!("completed first exit; no retry");
        return;
    }
    d.release_address(1, 0x1000).unwrap();
    d.map_private(1, 0x1000, 10).unwrap();
    let fresh = d.wait(A, 10, 20).unwrap();
    let second = d.thread_exit(10);
    println!("partial exit first={first:?} second={second:?}");
    assert_eq!(d.read_word(A), Ok(10));
    assert_eq!(d.take_completion(fresh), Err(Errno::Again));
}
