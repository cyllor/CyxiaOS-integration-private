// Narrow D05 effect-attribution diagnostic, not a production contract freeze.
// Source: R286 main checkpoint; old test bytes are preserved above this fragment.
#[test]
fn strict_attribution_same_policy_receive_is_not_applied() {
    let mut o = owner();
    o.send(SENDER, 1, b"initial", 1, || Ok(())).unwrap();
    let payload = action(32);
    let approved = work(1, &payload);
    o.accept(&approved, 0, 100, 20, || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    let batch = o.start_batch(21).unwrap().unwrap();
    let ticket = o.reserve(batch, RECEIVER, 1, 22, || Ok(()), || Ok(())).unwrap();
    o.finish_copy(batch, ticket, 23, |m| { assert_eq!(m.request_id(), 1); Ok(()) }).unwrap();
    let mut releases = 0;
    o.ack(batch, RECEIVER, 1, 24, || Ok(()), || { releases += 1; Ok(()) }).unwrap();
    assert_eq!(o.end_batch(batch, 25), Ok(1));
    assert_eq!((o.pending(), releases), (0, 1));
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
}

#[test]
fn strict_attribution_cross_lease_receive_keeps_custody_not_applied() {
    let mut o = owner();
    o.send(SENDER, 1, b"accepted", 1, || Ok(())).unwrap();
    let payload = action(8);
    let approved = work(1, &payload);
    o.accept(&approved, 0, 200, 20, || Ok(())).unwrap();
    let batch = o.start_batch(198).unwrap().unwrap();
    let ticket = o.reserve(batch, RECEIVER, 1, 199, || Ok(()), || Ok(())).unwrap();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    assert_eq!(o.finish_copy(batch, ticket, 200, |_| Err(Error::Denied)), Err(Error::Denied));
    assert_eq!(o.pending(), 1);
    o.finish_copy(batch, ticket, 201, |m| { assert_eq!(m.request_id(), 1); Ok(()) }).unwrap();
    o.finish_copy(batch, ticket, 202, |_| Ok(())).unwrap();
    let mut releases = 0;
    o.ack(batch, RECEIVER, 1, 203, || Ok(()), || { releases += 1; Ok(()) }).unwrap();
    o.ack(batch, RECEIVER, 1, 204, || Ok(()), || panic!("duplicate credit release")).unwrap();
    assert_eq!(o.end_batch(batch, 205), Ok(1));
    assert_eq!((o.pending(), releases), (0, 1));
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    // No cancellation without an authoritative no-effect proof.
    assert_eq!(o.expire(206, || Err(Error::Denied)), Err(Error::Denied));
    assert_eq!(o.report(&mut raw), Err(Error::NotReady));
}

#[test]
fn strict_attribution_original_send_receipt_survives_receive() {
    let mut o = owner();
    let next = fill(&mut o, 1, 8, 10);
    let payload = action(8);
    let approved = work(1, &payload);
    o.accept(&approved, 0, 200, 20, || Ok(())).unwrap();
    assert_eq!(o.send(SENDER, next, b"quota", 21, || Ok(())), Err(Error::NotReady));
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    let n = o.report(&mut raw).unwrap();
    let report = ApplyReportV1::decode(&raw[..n]).unwrap();
    assert!(approved.matches_report(report));
    assert_eq!((report.state, report.completed_ns), (ActionStatus::Applied, 21));
    let batch = o.start_batch(198).unwrap().unwrap();
    let ticket = o.reserve(batch, RECEIVER, 1, 199, || Ok(()), || Ok(())).unwrap();
    o.finish_copy(batch, ticket, 200, |m| { assert_eq!(m.request_id(), 1); Ok(()) }).unwrap();
    let mut releases = 0;
    o.ack(batch, RECEIVER, 1, 201, || Ok(()), || { releases += 1; Ok(()) }).unwrap();
    assert_eq!(o.end_batch(batch, 202), Ok(1));
    assert_eq!((o.pending(), releases), (7, 1));
    let mut after = [0; MAX_APPLY_REPORT_BYTES];
    assert_eq!(o.report(&mut after), Ok(n));
    assert_eq!(raw, after);
}
