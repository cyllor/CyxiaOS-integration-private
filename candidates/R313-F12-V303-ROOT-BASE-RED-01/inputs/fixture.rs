
    #[test]
    fn r312_root_headroom_rejects_unclosable_export() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1]).unwrap();
        let cpu = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        book.generation = u64::MAX - 3;
        let free = root.free();
        let seq = root.sequence();
        let batch = root.tail(1).unwrap();
        let result = book.export(&l, 1, &mut root, cpu.identity(), batch);
        assert_eq!(result.err(), Some(Error::Exhausted), "admitted export cannot reserve all possible root transitions");
        assert_eq!(book.generation, u64::MAX - 3);
        assert_eq!(root.free(), free);
        assert_eq!(root.sequence(), seq);
        assert_eq!(book.query(1).err(), Some(Error::Stale));
    }

    #[test]
    fn r312_root_headroom_preserves_admitted_receipt() {
        let mut rows = vec![FrameMeta::ZERO; COUNT];
        let l = ledger(&mut rows);
        let mut book = Custody::<4>::new(1).unwrap();
        let first = (90 * 1024 * 1024 / PAGE) as u32;
        let mut root = book.register::<8>(&l, Owner::Root, 1, &[first, first + 1]).unwrap();
        let cpu = book.register::<8>(&l, Owner::Cpu1, 1, &[]).unwrap();
        book.generation = u64::MAX - 4;
        let free = root.free();
        let batch = root.tail(1).unwrap();
        book.export(&l, 1, &mut root, cpu.identity(), batch).unwrap();
        assert_eq!(book.generation, u64::MAX - 3);
        assert_eq!(book.bind_group_quota(0, 1, 1, 1).err(), Some(QuotaError::Exhausted), "ordinary mutation consumed receipt recovery headroom");
        assert_eq!(book.generation, u64::MAX - 3);
        book.mark_unknown(1).unwrap();
        book.reconcile_cancel(&l, 1, &mut root, || Ok(())).unwrap();
        book.ack(1).unwrap();
        assert_eq!(book.generation, u64::MAX);
        assert_eq!(root.free(), free);
        assert_eq!(book.query(1).err(), Some(Error::Stale));
    }
