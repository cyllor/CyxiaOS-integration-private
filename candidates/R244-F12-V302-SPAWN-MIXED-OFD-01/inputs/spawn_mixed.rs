use cyxia_ai_fs::FileSystem;
use cyxia_posix::{Errno, OpenDescriptions, Process, limits::PROFILE, spawn::Mapping};

const MIXED: [Mapping; 3] = [
    Mapping { source: 0, target: 0 },
    Mapping { source: -2, target: 1 },
    Mapping { source: -3, target: 2 },
];

fn exercise_ample(maps: &[Mapping]) {
    let mut fs = FileSystem::new();
    let objects = OpenDescriptions::new();
    let parent = Process::new(&objects, 1).unwrap();
    let before = objects.snapshot();
    let preflight = parent.validate_spawn_descriptors(&fs, None, maps);
    let result = parent.spawn_descriptors(&fs, None, maps, 2);
    let after = objects.snapshot();
    println!("SPAWN_AMPLE preflight={preflight:?} result={:?} before={before:?} after={after:?}", result.as_ref().map(|_| ()));
    assert_eq!(preflight, Ok(()));
    match result {
        Ok(mut child) => {
            assert_eq!(after.live, before.live + 2);
            assert_eq!(after.references, before.references + 3);
            assert_eq!(after.fd_references, before.fd_references + 3);
            assert_eq!(child.close_all(&mut fs).unwrap().iter().flatten().count(), 0);
            assert_eq!(objects.snapshot(), before);
        }
        Err(error) => {
            assert_eq!(after, before, "failed spawn must not strand OFDs/references; error={error:?}");
            panic!("valid mapping with adequate OFD capacity rejected: {error:?}");
        }
    }
}

#[test]
fn mixed_ample_must_succeed_and_retire() { exercise_ample(&MIXED); }

#[test]
fn homogeneous_controls() {
    for source in [-2, -3] {
        exercise_ample(&[MIXED[0], Mapping { source, target: 1 }, Mapping { source, target: 2 }]);
    }
}

#[test]
fn mixed_one_free_must_reject_before_side_effects() {
    let fs = FileSystem::new();
    let objects = OpenDescriptions::new();
    let mut profile = PROFILE;
    profile.open_descriptions = 4;
    objects.set_boot_limits(profile).unwrap();
    let parent = Process::new(&objects, 1).unwrap();
    let before = objects.snapshot();
    assert_eq!(before.live, 3);
    assert_eq!(before.capacity, 4);
    let preflight = parent.validate_spawn_descriptors(&fs, None, &MIXED);
    let result = parent.spawn_descriptors(&fs, None, &MIXED, 2);
    let after = objects.snapshot();
    println!("SPAWN_ONE_FREE preflight={preflight:?} result={:?} before={before:?} after={after:?}", result.as_ref().map(|_| ()));
    assert_eq!(after, before, "rejection must preserve every observed inventory counter");
    assert_eq!(preflight, Err(Errno::Mfile));
    assert!(matches!(result, Err(Errno::Mfile)));
}
