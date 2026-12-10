// Append-only diagnostic fixture for the exact R280 PR247 test file.
// No existing historical tests are removed or relaxed. NOT_RUN on Rust.
// Do not treat this fragment or the guarded implementation as integrable.
fn send_witness_install(
    o: &mut Owner,
    old: u16,
    new: u16,
    version: u64,
    accepted: u64,
    until: u64,
    next_send: &mut u64,
    next_recv: &mut u64,
) {
    assert_ne!(old, new);
    assert_eq!(o.pending(), 0);
    let depth = old.min(new);
    *next_send = fill(o, *next_send, depth, accepted - 1);
    let payload = action(new);
    let approved = work(version, &payload);
    o.accept(&approved, version - 1, until, accepted, || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    let observed = accepted + 1;
    let expected = if new > old { Ok(()) } else { Err(Error::NotReady) };
    assert_eq!(o.send(SENDER, *next_send, b"real witness", observed, || Ok(())), expected);
    if new > old { *next_send += 1; }
    assert_eq!(o.pending(), usize::from(depth) + usize::from(new > old));
    let n = o.report(&mut raw).unwrap();
    let receipt = ApplyReportV1::decode(&raw[..n]).unwrap();
    assert!(approved.matches_report(receipt));
    assert_eq!((receipt.state, receipt.result, receipt.completed_ns), (ActionStatus::Applied, 0, observed));
    // A fresh admission or quota-only denial has already established the
    // receipt. Receive/ACK below only discharges existing FIFO obligations.
    o.retire(&receipt, || Ok(())).unwrap();
    let mut clock = accepted + 2;
    let mut released = 0;
    let count = o.pending();
    for _ in 0..count {
        let batch = o.start_batch(clock).unwrap().unwrap();
        let seq = *next_recv;
        let ticket = o.reserve(batch, RECEIVER, seq, clock, || Ok(()), || Ok(())).unwrap();
        o.finish_copy(batch, ticket, clock, |m| { assert_eq!(m.request_id(), seq); Ok(()) }).unwrap();
        o.ack(batch, RECEIVER, seq, clock, || Ok(()), || { released += 1; Ok(()) }).unwrap();
        assert_eq!(o.end_batch(batch, clock), Ok(1));
        *next_recv += 1;
        clock += 1;
    }
    assert_eq!(released, count);
    assert_eq!(o.pending(), 0);
    assert_eq!(o.report(&mut raw), Err(Error::Stale));
}

#[test]
fn send_witness_setup_all_four_live_predecessors() {
    for desired in [8u16, 32, 64, 128] {
        let mut o = owner();
        let mut send_seq = 1;
        let mut recv_seq = 1;
        if desired == 32 {
            // Default 32 -> 32 is not an effect. Reach live 32 from a
            // genuinely effective 8-slot predecessor instead.
            send_witness_install(&mut o, 32, 8, 1, 20, PREVIOUS_UNTIL, &mut send_seq, &mut recv_seq);
            send_witness_install(&mut o, 8, 32, 2, SWITCH, UNTIL, &mut send_seq, &mut recv_seq);
            assert_eq!(o.version(), 2);
        } else {
            send_witness_install(&mut o, 32, desired, 1, 20, UNTIL, &mut send_seq, &mut recv_seq);
            assert_eq!(o.version(), 1);
        }
        let now = SWITCH + 1_000;
        let next = fill(&mut o, send_seq, desired, now);
        assert_eq!(o.send(SENDER, next, b"at live quota", now, || Ok(())), Err(Error::NotReady));
        assert_eq!(o.pending(), usize::from(desired));
        // Observe the actual cap without leaving undischarged receive credit.
        let mut released = 0;
        for offset in 0..u64::from(desired) {
            let t = now + offset + 1;
            let seq = recv_seq + offset;
            let batch = o.start_batch(t).unwrap().unwrap();
            let ticket = o.reserve(batch, RECEIVER, seq, t, || Ok(()), || Ok(())).unwrap();
            o.finish_copy(batch, ticket, t, |m| { assert_eq!(m.request_id(), seq); Ok(()) }).unwrap();
            o.ack(batch, RECEIVER, seq, t, || Ok(()), || { released += 1; Ok(()) }).unwrap();
            assert_eq!(o.end_batch(batch, t), Ok(1));
        }
        assert_eq!(released, usize::from(desired));
        assert_eq!(o.pending(), 0);
        println!("SEND_WITNESS_LIVE_PREDECESSOR budget={desired} version={}", o.version());
    }
}

#[test]
fn send_witness_unchanged_policy_receive_observation() {
    // No normative change to dequeue semantics: observe the exact no-op
    // predecessor setup used by the original passing PR247 test.
    let mut o = owner();
    o.send(SENDER, 1, b"initial", 1, || Ok(())).unwrap();
    let payload = action(32);
    let approved = work(1, &payload);
    o.accept(&approved, 0, PREVIOUS_UNTIL, 20, || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    let batch = o.start_batch(21).unwrap().unwrap();
    let ticket = o.reserve(batch, RECEIVER, 1, 22, || Ok(()), || Ok(())).unwrap();
    o.finish_copy(batch, ticket, 23, |m| { assert_eq!(m.request_id(), 1); Ok(()) }).unwrap();
    let mut released = 0;
    o.ack(batch, RECEIVER, 1, 24, || Ok(()), || { released += 1; Ok(()) }).unwrap();
    assert_eq!(o.end_batch(batch, 25), Ok(1));
    assert_eq!(released, 1);
    assert_eq!(o.pending(), 0);
    match o.report(&mut raw) {
        Ok(n) => {
            let receipt = ApplyReportV1::decode(&raw[..n]).unwrap();
            assert!(approved.matches_report(receipt));
            println!("UNCHANGED_POLICY_RECEIVE_OBSERVED state={:?} completed_ns={}", receipt.state, receipt.completed_ns);
        }
        Err(e) => println!("UNCHANGED_POLICY_RECEIVE_OBSERVED report_error={e:?}"),
    }
}
