
// R291 observation only: the mock verifier is not a production authority.
// Preserve the normative batch APPLIED HOLD and all existing tests.
#[test]
fn batch_cancel_custody_growth_denied_proof_retains_work() {
    let mut o = owner();
    fill(&mut o, 1, 6, 10);
    let payload = action(64);
    let approved = work(1, &payload);
    o.accept(&approved, 0, 200, 20, || Ok(())).unwrap();
    let batch = o.start_batch(21).unwrap().unwrap();
    let mut reserves = 0;
    let mut releases = 0;
    for seq in 1..=5u64 {
        let now = 21 + seq;
        let ticket = o.reserve(batch, RECEIVER, seq, now, || Ok(()), || {
            reserves += 1; Ok(())
        }).unwrap();
        o.finish_copy(batch, ticket, now, |m| {
            assert_eq!(m.request_id(), seq); Ok(())
        }).unwrap();
        o.ack(batch, RECEIVER, seq, now, || Ok(()), || {
            releases += 1; Ok(())
        }).unwrap();
    }
    assert_eq!((o.pending(), reserves, releases), (1, 5, 5));
    assert_eq!(o.expire(200, || panic!("active batch must block proof")), Err(Error::Busy));
    assert_eq!(o.end_batch(batch, 200), Ok(5));
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    let mut proof_calls = 0;
    // The fifth authorized delivery in one batch exceeds the default limit 4.
    // A mock authority that knows this history rejects a no-effect assertion.
    assert_eq!(o.expire(201, || { proof_calls += 1; Err(Error::Denied) }), Err(Error::Denied));
    assert_eq!(proof_calls, 1);
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    assert_eq!(o.version(), 1);
    assert_eq!(o.accept(&work(2, &action(32)), 1, 400_000_000, 200_000_000,
        || panic!("unresolved work must block successor")), Err(Error::Busy));
    assert_eq!(o.pending(), 1);
    println!("BATCH_CANCEL_OBSERVED growth_delivered=5 proof_denied=true successor_blocked=true pending=1");
}

#[test]
fn batch_cancel_custody_no_operation_positive_control() {
    let mut o = owner();
    let payload = action(64);
    let approved = work(1, &payload);
    o.accept(&approved, 0, 200, 20, || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.pending(), 0);
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    assert_eq!(o.expire(199, || panic!("early proof")), Err(Error::Busy));
    // No send, reserve or copy occurred after acceptance; synthetic verifier
    // explicitly approves this bounded no-operation control, not live evidence.
    let mut proof_calls = 0;
    o.expire(200, || { proof_calls += 1; Ok(()) }).unwrap();
    assert_eq!(proof_calls, 1);
    let n = o.report(&mut raw).unwrap();
    let report = ApplyReportV1::decode(&raw[..n]).unwrap();
    assert!(approved.matches_report(report));
    assert_eq!((report.state, report.completed_ns), (ActionStatus::Cancelled, 200));
    assert_eq!(o.expire(201, || panic!("terminal proof repeated")), Err(Error::Busy));
    let mut after = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut after), Ok(n));
    assert_eq!(raw, after);
    println!("BATCH_CANCEL_OBSERVED no_operations=true proof_accepted=true terminal_preserved=true");
}
