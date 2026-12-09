"""Isolated host diagnostic only: no product patch or formal verdict."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

CHECKOUT = '70184f3824e7130fca632f3a38eb2eab2a24e643'
TREE = 'ab947bf29a013f0c42e5daa6f06a9960418cc0c7'
FIXTURE = r'''use cyxia_posix::futex::{FutexDomain, Key, WaitvEntry, WakeCause, ROBUST_LIST_HEAD_LEN};
use cyxia_posix::Errno;
const A: Key = Key::Private { space: 1, addr: 0x1000 };
const B: Key = Key::Private { space: 1, addr: 0x2000 };
const C: Key = Key::Private { space: 1, addr: 0x3000 };

#[test]
fn robust_owner_death_reports_matching_waitv_index() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d.map_private(1, 0x1000, 0).unwrap();
    d.map_private(1, 0x2000, 10).unwrap();
    d.set_robust_list(10, 0xabc, ROBUST_LIST_HEAD_LEN).unwrap();
    d.robust_add(10, B).unwrap();
    let t = d.waitv(&[WaitvEntry { key: A, expected: 0 }, WaitvEntry { key: B, expected: 10 }], 20).unwrap();
    let report = d.thread_exit(10).unwrap();
    let completion = d.take_completion(t).unwrap();
    println!("report={report:?} completion={completion:?}");
    assert_eq!(report.robust_woken, 1);
    assert_eq!(completion.cause, WakeCause::OwnerDied);
    assert_eq!(completion.waitv_index, 1);
}

#[test]
fn characterize_bad_robust_pending_exit_and_retry() {
    let mut d = FutexDomain::new();
    d.register_thread(10, 0).unwrap();
    d.register_thread(20, 1).unwrap();
    d.map_private(1, 0x2000, 10).unwrap();
    d.map_private(1, 0x3000, 0).unwrap();
    d.set_tid_address(10, B).unwrap();
    d.set_robust_list(10, 0xabc, ROBUST_LIST_HEAD_LEN).unwrap();
    d.robust_set_pending(10, A).unwrap(); // A is absent
    let own = d.wait(C, 0, 10).unwrap();
    let join = d.wait(B, 10, 20).unwrap();
    let first = d.thread_exit(10);
    println!("first={first:?} cpu={:?} tid_word={:?} parked_b={} parked_c={}", d.thread_cpu(10), d.read_word(B), d.parked_on(B), d.parked_on(C));
    // Characterization of the historical candidate, NOT an acceptance contract.
    assert_eq!(first, Err(Errno::Fault));
    assert_eq!(d.thread_cpu(10), Ok(0));
    assert_eq!(d.read_word(B), Ok(10));
    assert_eq!(d.take_completion(own), Err(Errno::Again));
    assert_eq!(d.take_completion(join), Err(Errno::Again));
    let second = d.thread_exit(10);
    println!("second={second:?} cpu={:?} tid_word={:?}", d.thread_cpu(10), d.read_word(B));
    let report = second.unwrap();
    assert!(report.tid_cleared);
    assert_eq!(report.waiters_completed, 1);
    assert_eq!(d.take_completion(own).unwrap().cause, WakeCause::ThreadExited);
    assert_eq!(d.take_completion(join).unwrap().cause, WakeCause::Woken);
}
'''

def main():
    root = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip())
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
    if git('rev-parse', 'HEAD') != CHECKOUT or git('rev-parse', 'HEAD^{tree}') != TREE or git('status', '--porcelain', '--untracked-files=all'):
        raise SystemExit('REFUSE: exact clean isolated checkout required')
    fixture = FIXTURE.encode('utf-8')
    print('fixture sha256:', hashlib.sha256(fixture).hexdigest(), flush=True)
    path = root / 'crates/posix/tests/r265_robust_diagnostics.rs'
    with path.open('xb') as handle:
        handle.write(fixture)
    try:
        cmd = ['cargo', 'test', '--locked', '--offline', '-p', 'cyxia-posix', '--features', 'futex-candidate', '--test', 'r265_robust_diagnostics', '--', '--nocapture', '--test-threads=1']
        print('argv:', cmd, flush=True)
        rc = subprocess.run(cmd, cwd=root, env={**os.environ, 'CARGO_INCREMENTAL': '0'}).returncode
    finally:
        path.unlink()
        if git('rev-parse', 'HEAD') != CHECKOUT or git('rev-parse', 'HEAD^{tree}') != TREE or git('status', '--porcelain', '--untracked-files=all'):
            raise SystemExit('REFUSE: unexpected checkout change after diagnostic')
    return rc

if __name__ == '__main__':
    sys.exit(main())
