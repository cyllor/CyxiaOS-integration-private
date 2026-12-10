
// R289 paired host diagnostic: batch behavior is a separate F04 observation.
// It does not resolve the historical batch APPLIED assertion, change the owner,
// or establish a new receipt contract. The two branches use the same FIFO.
fn batch_causality_observe(limit: Option<u16>, depth: u16) -> Vec<u8> {
    let mut o = owner();
    fill(&mut o, 1, depth, 10);
    if let Some(limit) = limit {
        o.accept(&work(1, &action(limit)), 0, 200, 20, || Ok(()))
            .unwrap();
    }
    let mut clock = 21u64;
    let mut seq = 1u64;
    let mut reserves = 0usize;
    let mut releases = 0usize;
    let mut batch_sizes = Vec::new();
    let mut raw = [0; MAX_APPLY_REPORT_BYTES];
    // At most depth nonempty batches; each either delivers at least one or
    // fails immediately. All new sends occurred before plan acceptance.
    for _ in 0..depth {
        if o.pending() == 0 {
            break;
        }
        let batch = o.start_batch(clock).unwrap().unwrap();
        let first = seq;
        for _ in 0..=depth {
            if o.pending() == 0 {
                break;
            }
            let before = o.pending();
            let before_reserves = reserves;
            let mut authorization_invoked = false;
            let reservation = o.reserve(
                batch,
                RECEIVER,
                seq,
                clock,
                || { authorization_invoked = true; Ok(()) },
                || { reserves += 1; Ok(()) },
            );
            match reservation {
                Err(Error::Busy) => {
                    // Busy at a full batch may precede authorization. Record
                    // the observed gate, never label it a proven authorized
                    // denial or synthesize APPLIED from it.
                    assert_eq!(o.pending(), before);
                    assert_eq!(reserves, before_reserves);
                    assert!(seq > first);
                    println!("BATCH_BOUNDARY next_seq={seq} pending={before} authorization_invoked={authorization_invoked}");
                    break;
                }
                Ok(ticket) => {
                    assert!(authorization_invoked);
                    assert_eq!(reserves, before_reserves + 1);
                    o.finish_copy(batch, ticket, clock, |m| {
                        assert_eq!(m.request_id(), seq);
                        Ok(())
                    }).unwrap();
                    assert_eq!(o.pending() + 1, before);
                    o.ack(batch, RECEIVER, seq, clock, || Ok(()), || {
                        releases += 1;
                        Ok(())
                    }).unwrap();
                    seq += 1;
                    clock += 1;
                }
                Err(e) => panic!("unexpected reserve result: {e:?}"),
            }
            if limit.is_some() {
                assert_eq!(o.report(&mut raw), Err(Error::NotReady));
            }
        }
        let delivered = o.end_batch(batch, clock).unwrap();
        assert!(delivered > 0);
        assert_eq!(u64::from(delivered), seq - first);
        batch_sizes.push(delivered);
        clock += 1;
    }
    assert_eq!(o.pending(), 0);
    assert_eq!(seq, u64::from(depth) + 1);
    assert_eq!((reserves, releases), (usize::from(depth), usize::from(depth)));
    assert!(o.start_batch(clock).unwrap().is_none());
    if limit.is_some() {
        assert_eq!(o.report(&mut raw), Err(Error::NotReady));
    }
    println!("BATCH_OBSERVATION policy={limit:?} depth={depth} sizes={batch_sizes:?} reserves={reserves} releases={releases}");
    batch_sizes
}

#[test]
fn batch_causality_paired_reference_shrink_and_growth() {
    // No new send after installation; isolate only the batch behavior.
    assert_eq!(batch_causality_observe(None, 6), vec![4, 2]);
    assert_eq!(batch_causality_observe(Some(8), 6), vec![1, 1, 1, 1, 1, 1]);
    assert_eq!(batch_causality_observe(Some(64), 6), vec![6]);
}

#[test]
fn batch_causality_paired_no_behavior_difference() {
    assert_eq!(batch_causality_observe(None, 1), vec![1]);
    assert_eq!(batch_causality_observe(Some(8), 1), vec![1]);
    assert_eq!(batch_causality_observe(Some(64), 1), vec![1]);
    assert_eq!(batch_causality_observe(None, 6), vec![4, 2]);
    assert_eq!(batch_causality_observe(Some(32), 6), vec![4, 2]);
}
