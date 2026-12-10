#!/usr/bin/env python3
"""R276 read-only characterization: isolated test worktree, no product patch."""
import argparse, hashlib, json, os, pathlib, re, subprocess, tempfile

HEAD = '9feb227e84c753ea39db4c03a7281b69288837a9'
TREE = '758bbc700fe913e6c49f2cdd93e72592c895022b'
TEST_FILE = 'crates/driver-virtio/src/block/batched.rs'
BLOBS = {
    TEST_FILE: '9a1699c8a3e6f858805105283e039912737d25a4',
    'crates/driver-virtio/src/cdi.rs': '29092112f90984cd9040ed85c4763c871af1d50c',
    'crates/driver-virtio/src/transport.rs': '4dc1fb6d0cc25bf1118b812a4849bd36ba9613ec',
    'crates/driver-virtio/src/reset.rs': 'de98617bd404db858e4e58a8d78a32e48e13beb6',
    'kernel/src/desktop/storage.rs': '3cee349e7add503b6209de7ea05f2a79190984f9',
    'crates/driver-virtio/Cargo.toml': '9fcb2c959c24aa16b463a0d829d006b5363d0fb7',
}
ANCHOR = b'    #[test]\n    fn predeadline_empty_poll_cannot_timeout_after_completion_during_ack() {'
TESTS = b'''    #[test]
    fn r276_fs_cdi_late_completion_and_expired_wait() {
        use crate::cdi::{BlockSessionV1, RequestStatus};
        use cyxia_contracts::{Generation, RedemptionId, TaskId};
        let (device, p, memory) = fixture();
        let mut session = BlockSessionV1::from_new_device(
            device, TaskId::new(4).unwrap(), Generation::new(2).unwrap(),
        );
        let key = session.next_key(RedemptionId::new(7).unwrap()).unwrap();
        assert_eq!(session.submit(key, Operation::Flush, &[0; 512], 250_000_000, &p), Ok(RequestStatus::Pending));
        p.idle_completion.set(Some((memory, 0, false)));
        p.idle_clock.set(Some(250_000_000));
        assert_eq!(session.poll(key, &mut [0; 512], &p), Err(Error::Timeout));
        assert_eq!(p.clock.get(), 250_000_000);
        assert_eq!(session.query(key), Ok(RequestStatus::Pending));
        assert_eq!(session.acknowledge(key), Err(Error::Busy));
        assert_eq!(session.poll(key, &mut [0; 512], &p), Ok(Some(Operation::Flush)));
        assert_eq!(session.acknowledge(key), Ok(()));
    }
    #[test]
    fn r276_fs_cdi_desktop_style_abandon_retains_unknown() {
        use crate::cdi::{BlockSessionV1, RequestStatus};
        use cyxia_contracts::{Generation, RedemptionId, TaskId};
        let (device, p, memory) = fixture();
        let mut session = BlockSessionV1::from_new_device(
            device, TaskId::new(4).unwrap(), Generation::new(2).unwrap(),
        );
        let key = session.next_key(RedemptionId::new(7).unwrap()).unwrap();
        assert_eq!(session.submit(key, Operation::Flush, &[0; 512], 250_000_000, &p), Ok(RequestStatus::Pending));
        p.idle_completion.set(Some((memory, 0, false)));
        p.idle_clock.set(Some(250_000_000));
        assert_eq!(session.poll(key, &mut [0; 512], &p), Err(Error::Timeout));
        session.abandon(Error::Timeout);
        assert_eq!(session.query(key), Ok(RequestStatus::Unknown(Error::Timeout)));
        assert_eq!(session.cancel(key), Err(Error::Busy));
        assert_eq!(session.acknowledge(key), Err(Error::Busy));
        assert_eq!(session.poll(key, &mut [0; 512], &p), Err(Error::Timeout));
        assert_eq!(session.next_key(RedemptionId::new(7).unwrap()), Err(Error::Timeout));
    }
    #[test]
    fn r276_fs_cdi_fresh_empty_poll_at_deadline() {
        use crate::cdi::{BlockSessionV1, RequestStatus};
        use cyxia_contracts::{Generation, RedemptionId, TaskId};
        let (device, p, _) = fixture();
        let mut session = BlockSessionV1::from_new_device(
            device, TaskId::new(4).unwrap(), Generation::new(2).unwrap(),
        );
        let key = session.next_key(RedemptionId::new(7).unwrap()).unwrap();
        assert_eq!(session.submit(key, Operation::Flush, &[0; 512], 250_000_000, &p), Ok(RequestStatus::Pending));
        p.clock.set(249_000_000);
        assert_eq!(session.poll(key, &mut [0; 512], &p), Ok(None));
        p.clock.set(250_000_000);
        assert_eq!(session.poll(key, &mut [0; 512], &p), Err(Error::Timeout));
        assert_eq!(session.query(key), Ok(RequestStatus::Unknown(Error::Timeout)));
        assert_eq!(session.acknowledge(key), Err(Error::Busy));
    }
    #[test]
    fn r276_fs_cdi_already_visible_flush_at_deadline() {
        use crate::cdi::{BlockSessionV1, RequestStatus};
        use cyxia_contracts::{Generation, RedemptionId, TaskId};
        let (device, p, memory) = fixture();
        let mut session = BlockSessionV1::from_new_device(
            device, TaskId::new(4).unwrap(), Generation::new(2).unwrap(),
        );
        let key = session.next_key(RedemptionId::new(7).unwrap()).unwrap();
        assert_eq!(session.submit(key, Operation::Flush, &[0; 512], 250_000_000, &p), Ok(RequestStatus::Pending));
        unsafe { complete(memory, 0, false, 0) };
        p.clock.set(250_000_000);
        assert_eq!(session.poll(key, &mut [0; 512], &p), Ok(Some(Operation::Flush)));
        assert_eq!(session.acknowledge(key), Ok(()));
    }

'''
CMD = ['cargo', '+1.95.0', 'test', '--locked', '--offline', '--target', 'x86_64-unknown-linux-gnu', '-p', 'cyxia-driver-virtio', '--lib', 'r276_fs_cdi_', '--', '--nocapture', '--test-threads=1']


def inject(raw):
    if raw.count(ANCHOR) != 1 or b'fn r276_fs_cdi_' in raw:
        raise ValueError('unexpected or already instrumented test source')
    return raw.replace(ANCHOR, TESTS + ANCHOR, 1)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source', required=True, type=pathlib.Path)
    ap.add_argument('--output', required=True, type=pathlib.Path)
    a = ap.parse_args()
    source, output = a.source.resolve(), a.output.resolve()
    if output == source or source in output.parents:
        raise ValueError('output must be outside source checkout')
    output.mkdir(parents=True, exist_ok=False)
    state = dict(classification='HOST_CHARACTERIZATION_ONLY', source=HEAD, source_tree=TREE, command=CMD, product_patch=None, formal_verdict=False, test_exit=None)
    try:
        if git(source, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode().split() != [HEAD, TREE]:
            raise ValueError('source identity mismatch')
        for name, sha in BLOBS.items():
            if git(source, 'rev-parse', 'HEAD:' + name).decode().strip() != sha:
                raise ValueError('source blob mismatch: ' + name)
        (output / 'source.txt').write_text(HEAD + '\n' + TREE + '\n')
        (output / 'source-blobs.json').write_text(json.dumps(BLOBS, sort_keys=True, indent=2) + '\n')
        with tempfile.TemporaryDirectory(prefix='r276-fs-cdi-') as temp:
            work = pathlib.Path(temp) / 'checkout'
            git(source, 'worktree', 'add', '--detach', str(work), HEAD)
            try:
                path = work / TEST_FILE
                before = path.read_bytes()
                if git(work, 'hash-object', TEST_FILE).decode().strip() != BLOBS[TEST_FILE]:
                    raise ValueError('test file preimage mismatch')
                path.write_bytes(inject(before))
                git(work, 'add', '--', TEST_FILE)
                if git(work, 'diff', '--cached', '--name-only').decode().splitlines() != [TEST_FILE]:
                    raise ValueError('unexpected test-only changes')
                (output / 'test-only.diff').write_bytes(git(work, 'diff', '--cached', '--binary'))
                state['test_tree'] = git(work, 'write-tree').decode().strip()
                (output / 'test-tree.txt').write_text(state['test_tree'] + '\n')
                (output / 'rust.txt').write_bytes(subprocess.check_output(['rustc', '+1.95.0', '-vV']))
                env = dict(os.environ, CARGO_TARGET_DIR=str(pathlib.Path(temp) / 'target'), CARGO_TERM_COLOR='never')
                with (output / 'cargo.log').open('wb') as f:
                    try:
                        state['test_exit'] = subprocess.run(CMD, cwd=work, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=480).returncode
                    except subprocess.TimeoutExpired:
                        state['timeout'] = True
                log = (output / 'cargo.log').read_text(errors='replace')
                expected = {x.decode() for x in re.findall(rb'fn (r276_fs_cdi_[a-z_]+)\(', TESTS)}
                records = re.findall(r'^test (?:[^ \n]*::)?(r276_fs_cdi_[a-z_]+) \.\.\. (ok|FAILED|ignored)$', log, re.M)
                state['actual_tests'] = records
                state['complete_expected_matrix'] = len(records) == len(expected) == 4 and {name for name, _ in records} == expected
                state['source_after'] = git(source, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode().split()
                if state['source_after'] != [HEAD, TREE]:
                    raise ValueError('original source moved during experiment')
            finally:
                git(source, 'worktree', 'remove', '--force', str(work))
    finally:
        state['evidence'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir()) if p.is_file()}
        (output / 'result.json').write_text(json.dumps(state, indent=2, sort_keys=True) + '\n')
    if state['test_exit'] is None:
        raise SystemExit(124)
    if state['test_exit'] == 0 and not (state.get('complete_expected_matrix') and all(v == 'ok' for _, v in state['actual_tests'])):
        raise SystemExit(1)
    raise SystemExit(state['test_exit'])


if __name__ == '__main__':
    main()
