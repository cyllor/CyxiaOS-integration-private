"""Non-integrable test-only injection; run only in a reviewed disposable checkout."""
import subprocess
from pathlib import Path

SHA = 'e4b3e6fe4312ca62be312966eca81dadcffadf99'
TREE = 'b8d7f5dca136b12c97fd28b9b6aa493e8ba5fe2d'
BLOB = 'e8e0b37b857409d3db89e4a6b68288ba8c105c8d'
PATH = Path('crates/kernel-core/src/v0301_candidate/page_transfer.rs')
ANCHOR = b'    #[test]\n    fn root_version_exhaustion_keeps_unknown_and_local_progress_separate() {'
TESTS = b'''    #[test]
    fn r260_headroom_root_reject_before_stranding_ack() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1]).unwrap();
        let mut cpu = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        let batch = root.tail(1).unwrap();
        book.export(&l, 1, &mut root, cpu.identity(), batch).unwrap();
        book.import(&l, 1, &mut cpu).unwrap();
        book.generation = u64::MAX - 2;
        let last = root.tail(1).unwrap();
        let before = (book.generation(), book.high, root.free(), root.owned(), root.sequence());
        assert_eq!(book.export(&l, 2, &mut root, cpu.identity(), last).err(), Some(Error::Exhausted), "new EXPORT must preserve original ACK and its own recovery budget");
        assert_eq!((book.generation(), book.high, root.free(), root.owned(), root.sequence()), before);
        assert_eq!(book.query(2).err(), Some(Error::Stale));
        assert_eq!(book.query(1).unwrap().state(), State::Imported);
        book.ack(1).unwrap();
        assert_eq!(book.generation(), u64::MAX - 1);
    }

    #[test]
    fn r260_headroom_root_exact_boundary_failed_and_duplicate_callback() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1]).unwrap();
        let mut cpu = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        let batch = root.tail(1).unwrap();
        book.export(&l, 1, &mut root, cpu.identity(), batch).unwrap();
        book.import(&l, 1, &mut cpu).unwrap();
        book.generation = u64::MAX - 5;
        let last = root.tail(1).unwrap();
        book.export(&l, 2, &mut root, cpu.identity(), last).unwrap();
        book.mark_unknown(2).unwrap();
        let before = (book.generation(), root.free(), root.sequence());
        assert_eq!(book.reconcile_cancel(&l, 2, &mut root, || Err(Error::Busy)).err(), Some(Error::Busy));
        assert_eq!((book.generation(), root.free(), root.sequence()), before);
        assert_eq!(book.query(2).unwrap().state(), State::Unknown);
        book.reconcile_cancel(&l, 2, &mut root, || Ok(())).unwrap();
        let done = (book.generation(), root.free(), root.sequence());
        book.reconcile_cancel(&l, 2, &mut root, || panic!("duplicate callback invoked")).unwrap();
        assert_eq!((book.generation(), root.free(), root.sequence()), done);
        book.ack(2).unwrap();
        book.ack(1).unwrap();
        assert_eq!(book.generation(), u64::MAX);
        assert_eq!((root.free(), cpu.free()), (1, 1));
    }

    #[test]
    fn r260_headroom_local_reserve_must_keep_reclaim_version() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let mut l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first]).unwrap();
        root.sequence = u64::MAX - 1;
        let before = (root.free(), root.owned(), root.sequence());
        let actor = FrameOwner { slot: 1, generation: 1 };
        assert_eq!(root.reserve(&mut l, actor).err(), Some(Error::Exhausted), "reserve must retain reclaim version");
        assert_eq!((root.free(), root.owned(), root.sequence()), before);
        assert!(l.exact_free(first).unwrap());
    }

    #[test]
    fn r260_headroom_local_exact_boundary_reclaim() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let mut l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first]).unwrap();
        root.sequence = u64::MAX - 2;
        let actor = FrameOwner { slot: 1, generation: 1 };
        let mut page = Some(root.reserve(&mut l, actor).unwrap());
        l.quarantine(page.as_ref().unwrap().handle()).unwrap();
        root.reclaim(&mut l, &mut page, |_| Ok(())).unwrap();
        assert!(page.is_none());
        assert_eq!((root.free(), root.sequence()), (1, u64::MAX));
    }

'''


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def main():
    if git('rev-parse', 'HEAD') != SHA or git('rev-parse', 'HEAD^{tree}') != TREE:
        raise SystemExit('wrong checkout')
    if git('status', '--porcelain', '--untracked-files=no'):
        raise SystemExit('tracked files not clean')
    if git('hash-object', str(PATH)) != BLOB:
        raise SystemExit('wrong preimage')
    original = PATH.read_bytes()
    if original.count(ANCHOR) != 1:
        raise SystemExit('fixture anchor mismatch')
    try:
        PATH.write_bytes(original.replace(ANCHOR, TESTS + ANCHOR, 1))
        print('test-only blob:', git('hash-object', str(PATH)), flush=True)
        cmd = ['cargo', '+1.95.0', 'test', '--locked', '--offline', '-p', 'cyxia-kernel-core', '--features', 'v0301-candidate,v0302-candidate', '--target', 'x86_64-unknown-linux-gnu', '--lib', 'r260_headroom_', '--', '--nocapture', '--test-threads=1']
        print('argv:', repr(cmd), flush=True)
        return subprocess.run(cmd, timeout=1200, check=False).returncode
    finally:
        PATH.write_bytes(original)
        if git('hash-object', str(PATH)) != BLOB:
            raise SystemExit('restore mismatch')


if __name__ == '__main__':
    raise SystemExit(main())
