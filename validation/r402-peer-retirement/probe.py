"""R402 isolated guard experiment. No production patch or formal proof."""
import hashlib, json, os, subprocess, sys, re, difflib
from pathlib import Path
from tests.host.test_signed_scheduler_settlement import source_program, BUSINESS
from tests.host.test_chromium_native_vm import block

out=Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=True)
source=BUSINESS.read_text()
actual=block(source,"fn remove_retiring_worker(")
marker="#[test] fn busy_recovery_attempt_returns_without_claiming_or_forgetting()"
program=source_program()
assert program.count(marker)==1
settlement_path=BUSINESS.parent/"signed_business"/"settlement.rs"
settlement=settlement_path.read_text()
mailbox_path=settlement_path.parent/"settlement"/"mailbox.rs"
assert mailbox_path.is_file()
base_const=Path("crates/kernel-core/src/control_plane/cpu0_v0199.rs").read_text()
assert "pub const BUSINESS_THREAD_ID_BASE: u64 = 0x100;" in base_const
guard = """    // Experiment only: scoped retirement after caller's existing stop proof.
    if cpu::registered_slot() != Some(slot) || task.id != 0x100 + slot as u64 {
        return Some(Err(cyxia_prototype::domains::Error::Auth));
    }
    if !settlement::retirement_slot_clear(slot) || !try_claim_settlement_scheduler() {
        return None;
    }
    Some(access_scheduler(|scheduler| scheduler.remove(task)))"""
old="    let _ = slot;\n    try_scheduler(|scheduler| scheduler.remove(task))"
assert actual.count(old)==1
candidate=actual.replace(old,guard)
extra="\n// Experiment only; caller is the actual fixed execution slot.\npub(super) fn retirement_slot_clear(slot: usize) -> bool {\n    MAILBOXES.get(slot).is_some_and(|mailbox| !mailbox.occupied())\n}\n"
patched_settlement=settlement+extra
(out/"retirement-original.rs").write_text(actual+"\n")
(out/"retirement-isolated.rs").write_text(candidate+"\n")
(out/"settlement-original.rs").write_text(settlement)
(out/"settlement-isolated.rs").write_text(patched_settlement)
(out/"candidate.diff").write_text("".join(difflib.unified_diff((actual+"\n").splitlines(True),(candidate+"\n").splitlines(True),fromfile="original",tofile="isolated"))+"".join(difflib.unified_diff(settlement.splitlines(True),patched_settlement.splitlines(True),fromfile="settlement-original",tofile="settlement-isolated")))
tests=r'''
fn r402_exit(d: Dispatch, cost: u64) -> settlement::Request {
    let mut r=request(d,cost);
    r.state=RunState::Exited;
    r
}
#[test] fn r402_exited_peer_with_other_applied() {
    let owner=grant(2);
    let peer=grant(3);
    CPU.set(2);
    suspend(owner,70_000);
    drop(recover().unwrap());
    assert!(settlement::occupied() && !settlement::pending());
    CPU.set(3);
    WALL_NOW.store(90_001,Ordering::Release);
    let receipt=settlement::submit(r402_exit(peer,20_000)).unwrap();
    assert_eq!(receipt.result,Ok(()));
    assert_eq!(receipt.request.dispatch,peer);
    assert_eq!(receipt.request.state,RunState::Exited);
    assert_eq!(inspect(|s|s.active(3)),None);
    assert_eq!(inspect(|s|s.cpu_spent_ns(2)),Ok(70_000));
    assert_eq!(inspect(|s|s.cpu_spent_ns(3)),Ok(20_000));
    let retired=remove_retiring_worker(3,peer.thread);
    println!("r402 exited peer retirement={retired:?}");
    assert!(settlement::occupied() && !settlement::pending());
    assert!(try_scheduler(|_|()).is_none());
    assert_eq!(inspect(|s|s.cpu_spent_ns(2)),Ok(70_000));
    assert_eq!(inspect(|s|s.cpu_spent_ns(3)),Ok(20_000));
    assert_eq!(retired,Some(Ok(())),"exited peer retirement blocked by unrelated APPLIED custody");
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Err(ScheduleError::Stale)));
    assert!(settlement::occupied());
}
#[test] fn r402_own_pending_and_applied_remain_held() {
    let peer=grant(3);
    let r=r402_exit(peer,20_000);
    assert!(try_claim_settlement_scheduler());
    assert!(settlement::submit(r).is_none());
    release_scheduler();
    assert!(settlement::pending());
    assert_eq!(remove_retiring_worker(3,peer.thread),None);
    let done=recover().unwrap();
    CPU.set(3);
    assert!(settlement::occupied() && !settlement::pending());
    assert_eq!(remove_retiring_worker(3,peer.thread),None);
    assert!(settlement::take(3).is_none());
    settlement::complete(done);
    assert_eq!(remove_retiring_worker(3,peer.thread),None);
    assert_eq!(receive(3).request.dispatch,peer);
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Ok(())));
    assert_eq!(inspect(|s|s.cpu_spent_ns(3)),Ok(20_000));
}
#[test] fn r402_active_and_gate_busy_controls() {
    let peer=grant(3);
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Err(ScheduleError::Busy)));
    WALL_NOW.store(90_001,Ordering::Release);
    assert_eq!(settlement::submit(r402_exit(peer,20_000)).unwrap().result,Ok(()));
    assert!(try_claim_settlement_scheduler());
    assert_eq!(remove_retiring_worker(3,peer.thread),None);
    release_scheduler();
    let stale=ObjectKey { id:peer.thread.id,generation:peer.thread.generation+1 };
    assert_eq!(remove_retiring_worker(3,stale),Some(Err(ScheduleError::Stale)));
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Ok(())));
    assert_eq!(inspect(|s|s.cpu_spent_ns(3)),Ok(20_000));
}
#[test] fn r402_wrong_registered_slot_and_actor_rejected() {
    let peer=grant(3);
    WALL_NOW.store(90_001,Ordering::Release);
    assert_eq!(settlement::submit(r402_exit(peer,20_000)).unwrap().result,Ok(()));
    CPU.set(2);
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Err(ScheduleError::Auth)));
    assert_eq!(remove_retiring_worker(2,peer.thread),Some(Err(ScheduleError::Auth)));
    CPU.set(3);
    assert_eq!(remove_retiring_worker(3,peer.thread),Some(Ok(())));
}
'''
cases=["r402_exited_peer_with_other_applied","r402_own_pending_and_applied_remain_held","r402_active_and_gate_busy_controls","r402_wrong_registered_slot_and_actor_rejected"]
result={"proof_class":"HOST_FUNCTION_EXTRACTION_ISOLATED_PROTOTYPE","formal_verdict":False,"source_modified":False,"cases":{}}
def execute(name,argv,limit):
    p=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=limit,env={**os.environ,"RUST_BACKTRACE":"1"})
    (out/(name+".log")).write_bytes(p.stdout)
    print(p.stdout.decode(errors="replace"),end="")
    return p.returncode,p.stdout.decode(errors="replace")
for mode,func in [("original",actual),("isolated",candidate)]:
    p=program
    if mode=="isolated":
        dest=out/"overlay"/"settlement.rs"
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(patched_settlement)
        mb=dest.parent/"settlement"/"mailbox.rs"
        mb.parent.mkdir(exist_ok=True)
        mb.write_bytes(mailbox_path.read_bytes())
        needle=str(settlement_path.resolve())
        assert p.count(needle)==1,needle
        p=p.replace(needle,str(dest))
    p=p.replace(marker,func+"\n"+tests+"\n"+marker)
    src=out/(mode+".rs")
    src.write_text(p)
    binary=out/(mode+"-probe")
    rc,_=execute(mode+"-build",[os.environ.get("RUSTC","rustc"),"--edition=2024","--test",str(src),"-o",str(binary)],120)
    result[mode+"_build_exit"]=rc
    result[mode+"_source_sha256"]=hashlib.sha256(src.read_bytes()).hexdigest()
    if rc!=0: continue
    for case in cases:
        rc,log=execute(mode+"-"+case,[str(binary),"--exact","native::"+case,"--nocapture"],20)
        result["cases"][mode+"/"+case]={"exit":rc,"executed":"running 1 test" in log,"log_sha256":hashlib.sha256(log.encode()).hexdigest(),"target_red":("exited peer retirement blocked by unrelated APPLIED custody" in log or "Some(Err(Auth))" in log)}
expected={("original",cases[0]):101,("original",cases[1]):0,("original",cases[2]):0,("original",cases[3]):101,**{("isolated",c):0 for c in cases}}
ok=all(result["cases"].get(m+"/"+c,{}).get("exit")==v and result["cases"][m+"/"+c]["executed"] for (m,c),v in expected.items())
ok=ok and all(result["cases"].get("original/"+c,{}).get("target_red") for c in (cases[0],cases[3]))
result["expected_comparison_matched"]=ok
(out/"result.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
print(json.dumps(result,indent=2))
sys.exit(0 if ok else 1)
