#!/usr/bin/env python3
"""Test-only migration on R288 exact strict GREEN. Owner and batch test stay unchanged.
No product verdict; independent batch obligation remains HOLD.
"""
from pathlib import Path
import sys

def one(s, old, new):
    assert s.count(old)==1,(old[:100],s.count(old))
    return s.replace(old,new,1)

def ipc_suffix(s):
    # All tests use identical successor time; 32 requires two real transitions.
    s=one(s,'const TRANSITION_AT: u64 = 100_000_020;', 'const TRANSITION_AT: u64 = 200_000_020;')
    begin=s.index('fn transition_seed('); end=s.index('\nfn transition_case(',begin)
    s=s[:begin]+'''// Establish a live predecessor using only actual send admission or quota denial.
// Return the real installed version and first queued request/receive sequence.
fn transition_seed(old: u16, depth: u64, until: u64) -> (Box<Owner>, u64, u64) {
    use cyxia_kernel_core::control_plane::apply_report_v1::{
        ActionStatus, ApplyReportV1, MAX_APPLY_REPORT_BYTES,
    };
    let mut o = Box::new(Owner::bind(1, 1, EP, S, |_, _| Ok(())).unwrap());
    let mut seq = 1u64;
    let steps = if old == 32 {
        vec![(32u16, 8u16, 1u64, 20u64, 180_000_000u64),
             (8, 32, 2, 100_000_020, until)]
    } else {
        vec![(32u16, old, 1u64, 20u64, until)]
    };
    let mut version = 0;
    let mut last = 0;
    for (prior, next, v, accepted, deadline) in steps {
        let n = u64::from(prior.min(next));
        let first = seq;
        for id in first..first + n {
            o.send(S, id, &id.to_le_bytes(), accepted - 1, || Ok(())).unwrap();
        }
        let payload = ipc_params(next);
        let approved = admission_work(v, &payload);
        o.accept(&approved, v - 1, deadline, accepted, || Ok(())).unwrap();
        let mut raw = [0; MAX_APPLY_REPORT_BYTES];
        assert_eq!(o.report(&mut raw), Err(OwnerError::NotReady));
        let witness = first + n;
        let expected = if next > prior { Ok(()) } else { Err(OwnerError::NotReady) };
        assert_eq!(o.send(S, witness, &witness.to_le_bytes(), accepted + 1, || Ok(())), expected);
        let count = n + u64::from(next > prior);
        assert_eq!(o.pending(), count as usize);
        let size = o.report(&mut raw).unwrap();
        let receipt = ApplyReportV1::decode(&raw[..size]).unwrap();
        assert!(approved.matches_report(receipt));
        assert_eq!((receipt.state, receipt.result, receipt.completed_ns),
                   (ActionStatus::Applied, 0, accepted + 1));
        o.retire(&receipt, || Ok(())).unwrap();
        let mut releases = 0;
        for id in first..first + count {
            let now = accepted + 2 + (id - first);
            let k = o.start_batch(now).unwrap().unwrap();
            let t = o.reserve(k, R, id, now, || Ok(()), || Ok(())).unwrap();
            o.finish_copy(k, t, now, |m| {
                assert_eq!(m.request_id(), id);
                assert_eq!(&m.bytes()[40..], &id.to_le_bytes());
                Ok(())
            }).unwrap();
            o.ack(k, R, id, now, || Ok(()), || { releases += 1; Ok(()) }).unwrap();
            assert_eq!(o.end_batch(k, now), Ok(1));
            last = now;
        }
        assert_eq!(releases, count);
        assert_eq!(o.pending(), 0);
        seq += count;
        version = v;
    }
    for id in seq..seq + depth {
        o.send(S, id, &id.to_le_bytes(), last + 1, || Ok(())).unwrap();
    }
    assert_eq!(o.pending(), depth as usize);
    (o, version, seq)
}
''' + s[end:]
    s=one(s,'let mut control = transition_seed(old, depth, TRANSITION_OLD_END);\n    let mut changed = transition_seed(old, depth, TRANSITION_OLD_END);','let (mut control, control_version, control_first) = transition_seed(old, depth, TRANSITION_OLD_END);\n    let (mut changed, version, first) = transition_seed(old, depth, TRANSITION_OLD_END);\n    assert_eq!((control_version, control_first), (version, first));')
    s=one(s,'let work = admission_work(2, &payload);','let work = admission_work(version + 1, &payload);')
    s=one(s,'.accept(&work, 1, TRANSITION_END, TRANSITION_AT, || Ok(()))','.accept(&work, version, TRANSITION_END, TRANSITION_AT, || Ok(()))')
    s=one(s,'let id = depth + 2;','let id = first + depth;')
    s=one(s,'let mut seq = 2;','let mut seq = first;')
    s=one(s,'(seq - 2, reservations, releases, batches),','(seq - first, reservations, releases, batches),')
    s=one(s,'.accept(&admission_work(3, &[32, 0, 4]), 2, now + 100, now, || Ok(()))','.accept(&admission_work(version + 2, &[32, 0, 4]), version + 1, now + 100, now, || Ok(()))')
    # Non-matrix cases. Preserve exact original assertions; rebind versions/IDs.
    s=s.replace('let mut o = transition_seed(', 'let (mut o, version, first) = transition_seed(')
    s=s.replace('admission_work(2, &ipc_params(', 'admission_work(version + 1, &ipc_params(')
    s=s.replace(')), 1, TRANSITION_END, TRANSITION_AT', ')), version, TRANSITION_END, TRANSITION_AT')
    s=s.replace('o.send(S, 34,', 'o.send(S, first + 32,')
    s=s.replace('u64::from(old) + 2, b"both refuse"', 'first + u64::from(old), b"both refuse"')
    s=s.replace('o.send(S, 10,', 'o.send(S, first + 8,')
    s=one(s,'admission_work(2, &payload), 1, TRANSITION_END', 'admission_work(version + 1, &payload), version, TRANSITION_END')
    return s

def contract(s):
    start=s.index('fn install_predecessor(');end=s.index('\nfn fill(',start)
    s=s[:start]+'''// Use the already validated send-witness fixture; no ordinary receive
// is permitted to establish an APPLIED receipt in these send-effect tests.
const HIST_SWITCH: u64 = 200_000_020;
const HIST_PREVIOUS_UNTIL: u64 = 300_000_000;
const HIST_UNTIL: u64 = 400_000_000;

fn install_predecessor(owner: &mut Owner, limit: u16, until: u64) -> (u64, u64) {
    let mut send_seq = 1;
    let mut recv_seq = 1;
    let version = if limit == 32 {
        send_witness_install(owner, 32, 8, 1, 20, 180_000_000, &mut send_seq, &mut recv_seq);
        send_witness_install(owner, 8, 32, 2, SWITCH, until, &mut send_seq, &mut recv_seq);
        2
    } else {
        send_witness_install(owner, 32, limit, 1, 20, until, &mut send_seq, &mut recv_seq);
        1
    };
    assert_eq!(send_seq, recv_seq);
    assert_eq!(owner.version(), version);
    (version, send_seq)
}
''' + s[end:]
    # Restrict changes to original four predecessor-dependent tests; leave all
    # existing witness/strict diagnostics and independent growth test byte-identical.
    start=s.index('fn all_twelve_budget_transitions');end=s.index('\n#[test]\nfn default_to_growth',start)
    a=s[start:end]
    import re
    a=re.sub(r'\b(PREVIOUS_UNTIL|SWITCH|UNTIL)\b',r'HIST_\1',a)
    a=re.sub(r'(?m)^(\s*)install_predecessor\(([^;]+)\);',r'\1let (version, first) = install_predecessor(\2);',a)
    a=a.replace('fill(&mut owner, 2,','fill(&mut owner, first,').replace('fill(&mut expired_during_action, 2,','fill(&mut expired_during_action, first,').replace('fill(&mut expired_before_action, 2,','fill(&mut expired_before_action, first,')
    a=a.replace('work(2,', 'work(version + 1,').replace('.accept(&approved, 1,', '.accept(&approved, version,').replace(')), 1, HIST_UNTIL', ')), version, HIST_UNTIL')
    return s[:start]+a+s[end:]

def ack(s):
    start=s.index('fn d05_retired_ack_after_policy_expiry_does_not_renew_or_change_report(');end=s.index('\nfn admission_work(',start)
    a=s[start:end]
    a=one(a,'for id in 1..=5 {','for id in 1..=8 {')
    a=one(a,'    let old = o.start_batch(3).unwrap().unwrap();','''    // First establish the true shrink effect, then discharge three FIFO entries.
    // The original ACK scenario still starts with five pending entries.
    assert_eq!(o.send(S, 9, b"quota witness", 2, || Ok(())), Err(OwnerError::NotReady));
    let mut witness = [0; MAX_APPLY_REPORT_BYTES];
    let witness_n = o.report(&mut witness).unwrap();
    let receipt = cyxia_kernel_core::control_plane::apply_report_v1::ApplyReportV1::decode(&witness[..witness_n]).unwrap();
    assert!(work.matches_report(receipt));
    assert_eq!(receipt.completed_ns, 2);
    assert_eq!(receipt.state, cyxia_kernel_core::control_plane::apply_report_v1::ActionStatus::Applied);
    let mut released = 0;
    for seq in 1..=3 {
        let k = o.start_batch(2).unwrap().unwrap();
        let t = o.reserve(k, R, seq, 2, || Ok(()), || Ok(())).unwrap();
        o.finish_copy(k, t, 2, |m| { assert_eq!(m.request_id(), seq); Ok(()) }).unwrap();
        o.ack(k, R, seq, 2, || Ok(()), || { released += 1; Ok(()) }).unwrap();
        assert_eq!(o.end_batch(k, 2), Ok(1));
    }
    assert_eq!((released, o.pending()), (3, 5));
    let old = o.start_batch(3).unwrap().unwrap();''')
    a=one(a,'o.reserve(old, R, 1, 4,','o.reserve(old, R, 4, 4,')
    a=one(a,'o.finish_copy(old, t, 5, |_| Ok(())).unwrap();','o.finish_copy(old, t, 5, |m| { assert_eq!(m.request_id(), 4); Ok(()) }).unwrap();')
    a=one(a,'o.ack(old, R, 1, 6, || Ok(()), || Ok(())).unwrap();','o.ack(old, R, 4, 6, || Ok(()), || { released += 1; Ok(()) }).unwrap();\n    assert_eq!(released, 4);')
    a=one(a,'let n = o.report(&mut before).unwrap();','let n = o.report(&mut before).unwrap();\n    assert_eq!((n, before), (witness_n, witness));')
    a=one(a,'            1,\n            20,','            4,\n            20,')
    a=one(a,'for seq in 2..=5 {','for seq in 5..=8 {')
    a=one(a,'3 * (seq - 2)','3 * (seq - 5)')
    a=one(a,'o.ack(current, R, seq, now + 2, || Ok(()), || Ok(()))\n            .unwrap();','o.ack(current, R, seq, now + 2, || Ok(()), || { released += 1; Ok(()) }).unwrap();')
    a=one(a,'assert_eq!(o.pending(), 0);','assert_eq!(o.pending(), 0);\n    assert_eq!(released, 8);')
    return s[:start]+a+s[end:]

if __name__=='__main__':
    root=Path(sys.argv[1]); tests=root/'crates/kernel-core/tests'
    ipc=tests/'v0301_ipc_notify.rs'; p=tests/'d05_transition_effect.rs'
    a=ipc.read_text(); marker='// Compare actual fresh sends against the previously effective policy'
    pos=a.index(marker); new=ack(a[:pos])+ipc_suffix(a[pos:]); new_contract=contract(p.read_text())
    ipc.write_text(new);p.write_text(new_contract)
