// Independent public-source diagnostic, not the original R345 request or a product patch.
use cyxia_prototype::{domains::*, features::RawFeatures, policy::*};

fn probe(action: Action, tag: &str) {
    let publisher = Publisher {
        object: ObjectKey { id: 7, generation: 1 },
        controller_epoch: 9,
    };
    let model = ModelBinding {
        generation: 1, model_hash: [3; 32], schema_hash: [5; 32],
    };
    let snapshot = Snapshot {
        sequence: 1, taken_ns: 10, ledger_generation: 3, core_generation: 2,
    };
    let target = ObjectKey { id: 1, generation: 1 };
    let choices = [Candidate { action, features: RawFeatures::default() }];
    let local = action.domain() != 16;
    let mut registry = Registry::new(11, publisher, model).unwrap();

    match CandidateSet::new(snapshot, target, model, &choices, Some(action)) {
        Ok(set) => {
            let before = registry.registered_action(set.hash(), 0);
            assert_eq!(before, Err(Error::Stale));
            let registered = registry.register(publisher, &set);
            let readback = registry.registered_action(set.hash(), 0);
            println!("OBS {tag} direct construct=OK register={registered:?} readback={readback:?}");
            if local {
                assert_eq!(registered, Ok(()));
                assert_eq!(readback, Ok(action));
            }
        }
        Err(error) => {
            println!("OBS {tag} direct construct={error:?} register=NOT_RUN readback=NOT_RUN");
            assert!(!local);
        }
    }
    assert_eq!(registry.version(), 0);

    let mut staged = Registry::new(11, publisher, model).unwrap();
    match staged.prepare_candidates(publisher, snapshot, target, model, &choices, Some(action)) {
        Ok(prepared) => {
            let hash = prepared.candidate_set().hash();
            assert_eq!(staged.registered_action(hash, 0), Err(Error::Stale));
            let committed = staged.commit_candidates(publisher, &prepared);
            let readback = staged.registered_action(hash, 0);
            println!("OBS {tag} staged prepare=OK commit={committed:?} readback={readback:?}");
            if local {
                assert_eq!(committed, Ok(()));
                assert_eq!(readback, Ok(action));
            }
        }
        Err(error) => {
            println!("OBS {tag} staged prepare={error:?} commit=NOT_RUN readback=NOT_RUN");
            assert!(!local);
        }
    }
    assert_eq!(staged.version(), 0);

    let mut baseline = Registry::new(11, publisher, model).unwrap();
    match baseline.register_baseline(publisher, snapshot, target, model, action) {
        Ok(hash) => {
            let readback = baseline.registered_action(hash, 0);
            println!("OBS {tag} baseline register=OK readback={readback:?}");
            if local { assert_eq!(readback, Ok(action)); }
        }
        Err(error) => {
            println!("OBS {tag} baseline register={error:?} readback=NOT_RUN");
            assert!(!local);
        }
    }
    assert_eq!(baseline.version(), 0);
}

#[test]
fn observe_registration_and_readback_without_publication() {
    probe(Action::CpuWeight(2), "LOCAL_CPU_WEIGHT");
    probe(Action::OfferCpu(1000), "D16_OFFER");
    probe(Action::Placement(2), "D16_PLACEMENT");
}
