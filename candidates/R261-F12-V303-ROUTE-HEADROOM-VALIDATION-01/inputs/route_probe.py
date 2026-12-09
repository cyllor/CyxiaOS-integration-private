"""Non-integrable test-only injection; run only in a reviewed disposable checkout."""
import subprocess
from pathlib import Path

SHA = 'e4b3e6fe4312ca62be312966eca81dadcffadf99'
TREE = 'b8d7f5dca136b12c97fd28b9b6aa493e8ba5fe2d'
BLOB = 'e8e0b37b857409d3db89e4a6b68288ba8c105c8d'
PATH = Path('crates/kernel-core/src/v0301_candidate/page_transfer.rs')
ANCHOR = b'    #[test]\n    fn root_version_exhaustion_keeps_unknown_and_local_progress_separate() {'
TESTS = b'''    #[test]
    fn r261_headroom_route_unrelated_import_must_not_strand_root_cancel() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1, first + 2]).unwrap();
        let mut cpu1 = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        let cpu2 = book.register::<8>(&l, Owner::Cpu2, 1, &[]).unwrap();
        let batch = root.tail(1).unwrap();
        book.export(&l, 1, &mut root, cpu1.identity(), batch).unwrap();
        book.import(&l, 1, &mut cpu1).unwrap();
        book.ack(1).unwrap();
        let inbound = cpu1.tail(1).unwrap();
        book.export(&l, 2, &mut cpu1, root.identity(), inbound).unwrap();
        root.sequence = u64::MAX - 2;
        let outgoing = root.tail(1).unwrap();
        let before_export = (book.generation(), book.high, root.free(), root.owned(), root.sequence());
        match book.export(&l, 3, &mut root, cpu2.identity(), outgoing) {
            Err(Error::Exhausted) => {
                assert_eq!((book.generation(), book.high, root.free(), root.owned(), root.sequence()), before_export);
                assert_eq!(book.query(3).err(), Some(Error::Stale));
                book.cancel(&l, 2, &mut cpu1).unwrap();
                book.ack(2).unwrap();
                assert_eq!((root.free(), cpu1.free(), cpu2.free()), (2, 1, 0));
                return;
            }
            Ok(_) => (),
            Err(e) => panic!("unexpected admission error: {:?}", e),
        }
        book.mark_unknown(3).unwrap();
        let before_import = (book.generation(), root.free(), root.owned(), root.sequence());
        match book.import(&l, 2, &mut root) {
            Err(Error::Exhausted) => {
                assert_eq!((book.generation(), root.free(), root.owned(), root.sequence()), before_import);
                assert_eq!(book.query(2).unwrap().state(), State::Pending);
                book.reconcile_cancel(&l, 3, &mut root, || Ok(())).unwrap();
                book.cancel(&l, 2, &mut cpu1).unwrap();
                assert_eq!((root.free(), cpu1.free(), cpu2.free()), (2, 1, 0));
            }
            Ok(_) => {
                assert_eq!(book.query(2).unwrap().state(), State::Imported);
                assert!(book.reconcile_cancel(&l, 3, &mut root, || Ok(())).is_ok(),
                    "unrelated IMPORT consumed the only ROOT cancellation version");
                assert_eq!((root.free(), cpu1.free(), cpu2.free()), (3, 0, 0));
            }
            Err(e) => panic!("unexpected landing error: {:?}", e),
        }
        book.ack(3).unwrap();
        book.ack(2).unwrap();
        assert_eq!(root.sequence(), u64::MAX);
    }

    #[test]
    fn r261_headroom_route_finished_export_must_not_leave_permanent_source_debt() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let mut l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1]).unwrap();
        let mut cpu = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        root.sequence = u64::MAX - 3;
        let batch = root.tail(1).unwrap();
        book.export(&l, 1, &mut root, cpu.identity(), batch).unwrap();
        book.import(&l, 1, &mut cpu).unwrap();
        book.ack(1).unwrap();
        assert_eq!(book.query(1).err(), Some(Error::Stale));
        assert_eq!((root.free(), root.sequence()), (1, u64::MAX - 2));
        let actor = FrameOwner { slot: 1, generation: 1 };
        let mut page = Some(root.reserve(&mut l, actor).expect("finished export must not strand unused source headroom"));
        l.quarantine(page.as_ref().unwrap().handle()).unwrap();
        root.reclaim(&mut l, &mut page, |_| Ok(())).unwrap();
        assert!(page.is_none());
        assert_eq!((root.free(), cpu.free(), root.sequence()), (1, 1, u64::MAX));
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
        cmd = ['cargo', '+1.95.0', 'test', '--locked', '--offline', '-p', 'cyxia-kernel-core', '--features', 'v0301-candidate,v0302-candidate', '--target', 'x86_64-unknown-linux-gnu', '--lib', 'r261_headroom_route_', '--', '--nocapture', '--test-threads=1']
        print('argv:', repr(cmd), flush=True)
        return subprocess.run(cmd, timeout=1200, check=False).returncode
    finally:
        PATH.write_bytes(original)
        if git('hash-object', str(PATH)) != BLOB:
            raise SystemExit('restore mismatch')


if __name__ == '__main__':
    raise SystemExit(main())
