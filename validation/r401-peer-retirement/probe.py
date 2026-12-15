"""Public-source HOST diagnostic only. No product changes or formal verdict."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from tests.host.test_signed_scheduler_settlement import source_program, BUSINESS
from tests.host.test_chromium_native_vm import block

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
marker = "#[test] fn busy_recovery_attempt_returns_without_claiming_or_forgetting()"
program = source_program()
assert program.count(marker) == 1
actual = block(BUSINESS.read_text(), "fn remove_retiring_worker(")
tests = r'''
#[test] fn r401_unoccupied_retirement_control() {
    let peer = grant(3);
    assert_eq!(remove_retiring_worker(3, peer.thread), Some(Err(ScheduleError::Busy)));
    CPU.set(3);
    WALL_NOW.store(90_001, Ordering::Release);
    let receipt = settlement::submit(request(peer, 20_000)).unwrap();
    assert_eq!(receipt.result, Ok(()));
    assert_eq!(inspect(|s| s.active(3)), None);
    assert_eq!(remove_retiring_worker(3, peer.thread), Some(Ok(())));
    assert_eq!(remove_retiring_worker(3, peer.thread), Some(Err(ScheduleError::Stale)));
    assert_eq!(inspect(|s| s.cpu_spent_ns(3)), Ok(20_000));
}
#[test] fn r401_settled_peer_retirement_with_unrelated_applied_custody() {
    let owner = grant(2);
    let peer = grant(3);
    CPU.set(2); // publish from the original execution slot, not the last admitted peer
    suspend(owner, 70_000);
    drop(recover().unwrap());
    assert!(settlement::occupied() && !settlement::pending());
    assert_eq!(inspect(|s| s.cpu_spent_ns(2)), Ok(70_000));
    CPU.set(3);
    WALL_NOW.store(90_001, Ordering::Release);
    let receipt = settlement::submit(request(peer, 20_000)).unwrap();
    assert_eq!(receipt.result, Ok(()));
    assert_eq!(receipt.request.dispatch, peer);
    assert_eq!(inspect(|s| s.active(3)), None);
    assert_eq!(inspect(|s| s.cpu_spent_ns(3)), Ok(20_000));
    assert!(try_scheduler(|_| ()).is_none());
    let retired = remove_retiring_worker(3, peer.thread);
    println!("r401 retirement={retired:?}; occupied={}", settlement::occupied());
    // Desired progress property: only the unrelated receipt remains held.
    assert_eq!(retired, Some(Ok(())), "settled peer retirement blocked by unrelated APPLIED custody");
    assert!(settlement::occupied() && !settlement::pending());
    assert!(try_scheduler(|_| ()).is_none());
    assert_eq!(inspect(|s| s.cpu_spent_ns(2)), Ok(70_000));
    assert_eq!(inspect(|s| s.cpu_spent_ns(3)), Ok(20_000));
}
'''
program = program.replace(marker, actual + "\n" + tests + "\n" + marker)
src = out / "probe.rs"
src.write_text(program)
results = {"proof_class":"HOST_FUNCTION_EXTRACTION_DIAGNOSTIC","formal_verdict":False,"production_patch":None,"generated_sha256":hashlib.sha256(src.read_bytes()).hexdigest(),"cases":{}}
def run(name, argv, limit):
    try:
        p = subprocess.run(argv, env={**os.environ, "RUST_BACKTRACE":"1"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=limit)
        (out / (name + ".log")).write_bytes(p.stdout)
        print(p.stdout.decode(errors="replace"), end="")
        return p.returncode
    except subprocess.TimeoutExpired as e:
        (out / (name + ".log")).write_bytes(e.stdout or b"")
        return None
binary = out / "probe"
rc = run("build", [os.environ.get("RUSTC","rustc"),"--edition=2024","--test",str(src),"-o",str(binary)], 120)
results["build_exit_code"] = rc
if rc == 0:
    for name in ("r401_unoccupied_retirement_control","r401_settled_peer_retirement_with_unrelated_applied_custody"):
        rc = run(name, [str(binary),"--exact","native::"+name,"--nocapture"], 15)
        log = (out/(name+".log")).read_text(errors="replace")
        results["cases"][name] = {"exit_code":rc,"executed":("running 1 test" in log),"verdict":("PASS" if rc==0 and "1 passed; 0 failed" in log else "FAIL" if rc not in (0,None) and "running 1 test" in log else "NOT_RUN")}
(out/"result.json").write_text(json.dumps(results,indent=2,sort_keys=True)+"\n")
print(json.dumps(results,indent=2,sort_keys=True))
sys.exit(0 if rc == 0 and len(results["cases"])==2 and all(x["verdict"]=="PASS" for x in results["cases"].values()) else 1)
