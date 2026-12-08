"""Verify historical checkout identity and reconstruct the exact R233 auxiliary producer in isolation."""
import hashlib, pathlib, subprocess, sys, tempfile, ast
P=pathlib.Path(__file__).resolve().parent
SRC=pathlib.Path(sys.argv[1]).resolve(strict=True)
def git(*args):
    return subprocess.check_output(['git','-C',str(SRC),*args])
assert git('rev-parse','HEAD','HEAD^{tree}').decode().splitlines()==['a3d6c639cb2181c21a8cefc6c6ab1c60f5c9d140','cf000a4cb4601f57aaa7611306e49225296849e6']
def blob(b): return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
assert hashlib.sha256((P/'r233.patch').read_bytes()).hexdigest()=='8d18b5b31019eb78c2e6d8dea3fb93ed367e46ac439f292854b12c4ccc57eefd'
entry=git('show','HEAD:tools/os_scm_probe.py')
assert blob(entry)=='35cbf62a7cb58ca720cd6eef835c798783683feb'
checks=next(ast.literal_eval(n.value) for n in ast.parse(entry).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CHECKS' for t in n.targets))
fixture=(P/'marker_fixture.py').read_bytes()
assert hashlib.sha256(fixture).hexdigest()=='5365c9bf202f18bc6d5ad58e9d15f7045d1c5b83d1b3044691054ac673ff5931'
assert checks==next(ast.literal_eval(n.value) for n in ast.parse(fixture).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='checks' for t in n.targets))
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t); (root/'tools').mkdir()
    for name,expected in [('os_signal_restart.py','e870ae90a049f4c1578fa98881fecd6c99309466'),('test_os_signal_restart.py','cc280d0a6ec83ce73525de74a44fc1f36e8dc0fa')]:
        b=git('show','HEAD:tools/'+name); assert blob(b)==expected
        (root/'tools'/name).write_bytes(b)
    subprocess.run(['git','apply','--check',str(P/'r233.patch')],cwd=root,check=True)
    subprocess.run(['git','apply',str(P/'r233.patch')],cwd=root,check=True)
    for name,expected in [('os_signal_restart.py','6c60e8d433c00d04ee03f2574710c6034883830d'),('test_os_signal_restart.py','0114b11b761e53a89116324721d3a843d8ac81a7')]:
        b=(root/'tools'/name).read_bytes(); assert blob(b)==expected
        (root/('applied-'+name)).write_bytes(b)
    rc=subprocess.run([sys.executable,'-B',str(P/'marker_fixture.py'),str(root)],check=False).returncode
    raise SystemExit(rc)
