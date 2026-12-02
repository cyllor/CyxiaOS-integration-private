from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text(); marker='fn acct_bounded_dfs() {'; start=s.index(marker)+len(marker); end=s.index('    let max_depth = 6usize;',start); alphabet=s[start:end]
addition='''
// R90 isolated diagnostic; no production edits or formal proof promotion.
#[test]
fn r90_quota_search_depth_audit() {'''+alphabet+'''
    use std::collections::{HashMap, VecDeque};
    let limit = 6usize;
    let budget = 200_000usize;
    let replay = |path: &[usize]| {
        let mut w = make_acct();
        for &i in path { w.step(alphabet[i]); }
        w.fingerprint()
    };
    let mut bfs: HashMap<Vec<u64>, usize> = HashMap::new();
    let mut frontier = VecDeque::from([Vec::<usize>::new()]);
    let mut visits = 0;
    let mut by_depth = [0usize; 7];
    while let Some(path) = frontier.pop_front() {
        visits += 1;
        assert!(visits <= budget, "frontier not exhausted");
        let fp = replay(&path);
        if bfs.contains_key(&fp) { continue; }
        bfs.insert(fp, path.len());
        by_depth[path.len()] += 1;
        if path.len() < limit {
            for i in 0..alphabet.len() {
                let mut child = path.clone(); child.push(i); frontier.push_back(child);
            }
        }
    }
    let mut first: HashMap<Vec<u64>, usize> = HashMap::new();
    let mut frontier = vec![Vec::<usize>::new()];
    let mut first_visits = 0;
    let mut skipped_shallower = 0;
    while let Some(path) = frontier.pop() {
        first_visits += 1;
        assert!(first_visits <= budget, "frontier not exhausted");
        let fp = replay(&path);
        if let Some(&d) = first.get(&fp) {
            if path.len() < d { skipped_shallower += 1; }
            continue;
        }
        first.insert(fp, path.len());
        if path.len() < limit {
            for i in (0..alphabet.len()).rev() {
                let mut child = path.clone(); child.push(i); frontier.push(child);
            }
        }
    }
    let mut depth_aware: HashMap<Vec<u64>, usize> = HashMap::new();
    let mut frontier = vec![Vec::<usize>::new()];
    let mut corrected_visits = 0;
    while let Some(path) = frontier.pop() {
        corrected_visits += 1;
        assert!(corrected_visits <= budget, "frontier not exhausted");
        let fp = replay(&path);
        if depth_aware.get(&fp).is_some_and(|&d| d <= path.len()) { continue; }
        depth_aware.insert(fp, path.len());
        if path.len() < limit {
            for i in (0..alphabet.len()).rev() {
                let mut child = path.clone(); child.push(i); frontier.push(child);
            }
        }
    }
    let omitted = bfs.keys().filter(|fp| !first.contains_key(*fp)).count();
    assert_eq!(first.len(),319);
    assert_eq!(bfs.len(),434);
    assert_eq!(omitted,115);
    assert_eq!(bfs,depth_aware, "minimum-depth search must match BFS fingerprint/depth map");
    println!("first_hit={} BFS={} depth_aware={} omitted={} shallower_skipped={} depth_counts={:?} visits_first={} visits_BFS={} visits_depth_aware={} frontier_exhausted=true; same fingerprint only",first.len(),bfs.len(),depth_aware.len(),omitted,skipped_shallower,by_depth,first_visits,visits,corrected_visits);
}
'''
p.write_text(s+addition)
