// Test-only overlay appended to the exact historical PR247 fixture.
#[test]
fn lease_edges_bidirectional_matrix() {
    // Each cell starts from a fresh owner: no pre-existing effect receipt.
    for (old, new) in [(8u16, 64u16), (64, 8)] {
        for predecessor_boundary in [true, false] {
            let current_until = if predecessor_boundary { UNTIL } else { 150_000_000 };
            let edge = if predecessor_boundary { PREVIOUS_UNTIL } else { current_until };
            for (now, before_edge) in [(edge - 1, true), (edge, false), (edge + 1, false)] {
                let mut o = owner();
                install_predecessor(&mut o, old, PREVIOUS_UNTIL);
                let depth = old.min(new);
                let next = fill(&mut o, 2, depth, SWITCH - 1);
                let payload = action(new);
                let approved = work(2, &payload);
                o.accept(&approved, 1, current_until, SWITCH, || Ok(())).unwrap();
                let mut raw = [0; MAX_APPLY_REPORT_BYTES];
                assert_eq!(o.report(&mut raw), Err(Error::NotReady));
                let current_live = now < current_until;
                let allow = !current_live || old < new;
                assert_eq!(o.send(SENDER, next, b"edge", now, || Ok(())),
                    if allow { Ok(()) } else { Err(Error::NotReady) });
                assert_eq!(o.pending(), usize::from(depth) + usize::from(allow));
                if before_edge {
                    let n = o.report(&mut raw).unwrap();
                    let receipt = ApplyReportV1::decode(&raw[..n]).unwrap();
                    assert!(approved.matches_report(receipt));
                    assert_eq!((receipt.state, receipt.completed_ns), (ActionStatus::Applied, now));
                    // The originally witnessed receipt survives both expiry boundaries.
                    let later = UNTIL + 1;
                    let _ = o.send(SENDER, next + 1, b"later", later, || Ok(()));
                    let mut after = [0; MAX_APPLY_REPORT_BYTES];
                    assert_eq!(o.report(&mut after), Ok(n));
                    assert_eq!(after, raw);
                } else {
                    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
                }
                println!("LEASE_EDGE old={old} new={new} predecessor_boundary={predecessor_boundary} now={now} expected_effect={before_edge}");
            }
        }
    }
}

#[test]
fn lease_edges_receive_completion_observation() {
    // Observe receipt timing, do not make a new normative ruling on batch effects.
    // A previously reserved receive must finish and ACK even after policy expiry.
    let mut o = owner();
    o.send(SENDER, 1, b"accepted", 1, || Ok(())).unwrap();
    let end = 200;
    o.accept(&work(1, &action(8)), 0, end, 20, || Ok(())).unwrap();
    let batch = o.start_batch(end - 2).unwrap().unwrap();
    let ticket = o.reserve(batch, RECEIVER, 1, end - 1, || Ok(()), || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    o.finish_copy(batch, ticket, end, |m| { assert_eq!(m.request_id(), 1); Ok(()) }).unwrap();
    assert_eq!(o.pending(), 0);
    match o.report(&mut raw) {
        Ok(n) => {
            let report = ApplyReportV1::decode(&raw[..n]).unwrap();
            println!("BATCH_EFFECT_OBSERVED state={:?} completed_ns={}", report.state, report.completed_ns);
        }
        Err(e) => println!("BATCH_EFFECT_OBSERVED report_error={e:?}"),
    }
    let mut released = 0;
    o.ack(batch, RECEIVER, 1, end + 1, || Ok(()), || { released += 1; Ok(()) }).unwrap();
    assert_eq!(released, 1);
    assert_eq!(o.end_batch(batch, end + 2), Ok(1));
}
