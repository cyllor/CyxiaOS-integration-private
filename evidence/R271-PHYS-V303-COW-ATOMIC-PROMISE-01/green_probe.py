#!/usr/bin/env python3
"""Run unchanged original RED fixture and all linux_vm module tests on staged candidate tree."""
import ast, hashlib, json, pathlib, subprocess, sys, tempfile
root=pathlib.Path(sys.argv[1]).resolve()
mode=sys.argv[2]
assert mode in ("on","off")
def git(*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
assert git("rev-parse","HEAD")=="91d2883bf7551dc92e82d233546441c47eed5c8e"
assert git("rev-parse","HEAD^{tree}")=="5fa4c26ea1d1fc926a7f0ad1c048714353ba5b44"
assert git("write-tree")=="a05569a34f94ccf2e7ea8f01b7e782ef63817a0f"
assert not git("diff","--name-only"), "unstaged change"
source=root/"crates/kernel-core/src/security/linux_vm.rs"
assert hashlib.sha256(source.read_bytes()).hexdigest()=="7e8fc196e6726fa9d4f8779a73a0e6670b25e6fd181b3c411d5955d8e2fc522a"
assert git("hash-object",str(source))=="3651680e65765ce5af354d6b9e577274c4c558e2"
original=pathlib.Path(__file__).with_name("cow_probe.py").read_bytes()
assert hashlib.sha256(original).hexdigest()=="f81cd6fac08564a1ef73dd4ebeb7074f5f3cbdd0e5d6c090fd462841e201d8c1"
node=next(n for n in ast.parse(original).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="TESTS" for t in n.targets))
fixture=ast.literal_eval(node.value)
assert hashlib.sha256(fixture.encode()).hexdigest()=="d0cddfe70acd0909abb4730f447a05e810f77905cf927f3fbc0195ca33d9da9e"
with tempfile.TemporaryDirectory(prefix="cyxia-r271-") as d:
    h=pathlib.Path(d)/"probe.rs"
    h.write_text("#[path = "+json.dumps(str(source))+"]\nmod linux_vm;\n"+fixture,encoding="utf-8")
    binary=pathlib.Path(d)/"probe"
    argv=["rustc","+1.95.0","--edition=2024","--target=x86_64-unknown-linux-gnu","--test","-C","overflow-checks="+mode,"-C","opt-level="+("0" if mode=="on" else "3"),str(h),"-o",str(binary)]
    print("compile argv:",json.dumps(argv),flush=True)
    c=subprocess.run(argv,timeout=180)
    print("compile_exit:",c.returncode,flush=True)
    if c.returncode: sys.exit(c.returncode)
    run=subprocess.run([str(binary),"--nocapture","--test-threads=1"],timeout=120)
    print("test_exit:",run.returncode,flush=True)
    sys.exit(run.returncode)
