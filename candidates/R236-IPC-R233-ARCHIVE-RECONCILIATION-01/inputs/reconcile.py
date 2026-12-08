#!/usr/bin/env python3
"""Reconstruct a corrected supplementary evidence archive; never run Guest or edit checkout."""
import hashlib, io, json, subprocess, tarfile, tempfile
from pathlib import Path

BASE = 'a3d6c639cb2181c21a8cefc6c6ab1c60f5c9d140'
TREE = 'cf000a4cb4601f57aaa7611306e49225296849e6'
ORIGINAL = 'ab536ac4d2fa63733d511af5c843f32bd4d12c49'
TESTED = 'a996cfcf4c6f7530c7d82e3c025e77742d30d6de'
EXPECTED = {
    'os_signal_restart.py': ('e870ae90a049f4c1578fa98881fecd6c99309466', '6c60e8d433c00d04ee03f2574710c6034883830d', '89f427d8ffa9c9b7f612a0442c6ad842f1bced745840945cabf14fc88f69c3ac', 12480),
    'test_os_signal_restart.py': ('cc280d0a6ec83ce73525de74a44fc1f36e8dc0fa', '0114b11b761e53a89116324721d3a843d8ac81a7', 'a9388383c83cbee6b0f6764ebccd23c4a017eebfd3a8b7b8f165da358fa00493', 17328),
}

def sha(b): return hashlib.sha256(b).hexdigest()
def blob(b): return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
def require(ok, what):
    if not ok: raise ValueError(what)

def audit(preimages, inputs, output):
    patch = (inputs/'patch.diff').read_bytes()
    original = (inputs/'evidence.tar.xz').read_bytes()
    manifest = (inputs/'manifest.json').read_bytes()
    require(sha(patch)=='8d18b5b31019eb78c2e6d8dea3fb93ed367e46ac439f292854b12c4ccc57eefd', 'patch identity')
    require(sha(original)=='0d59465bb64b6ffaae63a3ad5fa9f1d6da602d36e8e525764f7de50ce003685d', 'original archive identity')
    require(sha(manifest)=='7ed2a115838b355b034d3382b6cf6c659b497c476a2a3bf839f3c520d5f143a3', 'manifest identity')
    m=json.loads(manifest)
    require(m['patch_sha256']==sha(patch) and m['evidence_sha256']==sha(original), 'manifest binding')
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); (root/'tools').mkdir()
        for name,(old,_,_,_) in EXPECTED.items():
            require(blob(preimages[name])==old,'preimage '+name)
            (root/'tools'/name).write_bytes(preimages[name])
        p=root/'patch.diff'; p.write_bytes(patch)
        subprocess.run(['git','apply','--check',str(p)],cwd=root,check=True,timeout=10)
        subprocess.run(['git','apply',str(p)],cwd=root,check=True,timeout=10)
        final={name:(root/'tools'/name).read_bytes() for name in EXPECTED}
        for name,(_,new,digest,size) in EXPECTED.items():
            require((blob(final[name]),sha(final[name]),len(final[name]))==(new,digest,size),'candidate '+name)
    with tarfile.open(fileobj=io.BytesIO(original),mode='r:xz') as tf:
        members=tf.getmembers(); names=[x.name for x in members]
        require(len(names)==11 and len(set(names))==11,'original member count')
        require(all(x.isfile() and x.size<=100000 and not x.name.startswith('/') and '..' not in Path(x.name).parts for x in members),'archive member bounds')
        files={x.name:tf.extractfile(x).read() for x in members}
    old=files['candidate/os_signal_restart.py']
    require(old!=final['os_signal_restart.py'] and len(old)==12151,'known stale copy')
    require('candidate/test_os_signal_restart.py' not in files,'known missing test copy')
    correction={'kind':'evidence_copy_reconciliation_only','original_private_commit':ORIGINAL,'original_archive_sha256':sha(original),'patch_sha256':sha(patch),'original_manifest_sha256':sha(manifest),'source_checkout':BASE,'source_tree':TREE,'previously_tested_tree':TESTED,'stale_runner_sha256':sha(old),'preserved_original_members':{k:sha(v) for k,v in files.items() if k!='candidate/os_signal_restart.py'},'reconstructed':{k:{'sha256':sha(v),'git_blob':blob(v),'bytes':len(v)} for k,v in final.items()},'prior_guest_artifact':16175471497,'prior_guest_artifact_sha256':'e16649200d9ee89d321e9dc70112bee27a77445b5c013b29bb2ccdeabb63b4b6','new_product_execution':False,'formal_verdict':'NOT_RUN'}
    for name,data in final.items(): files['candidate/'+name]=data
    files['correction.json']=(json.dumps(correction,sort_keys=True,indent=2)+'\n').encode()
    # Separate archive, original remains immutable. Deterministic member metadata.
    with output.open('xb') as dst, tarfile.open(fileobj=dst,mode='w:xz',format=tarfile.USTAR_FORMAT) as tf:
        for name,data in sorted(files.items()):
            info=tarfile.TarInfo(name); info.size=len(data); info.mode=0o644; tf.addfile(info,io.BytesIO(data))
    print(json.dumps({'supplement_sha256':sha(output.read_bytes()),'supplement_bytes':output.stat().st_size,'members':len(files),'correction':correction},indent=2,sort_keys=True))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('checkout',type=Path); p.add_argument('inputs',type=Path); p.add_argument('output',type=Path); a=p.parse_args()
    def git(*args): return subprocess.check_output(['git','-C',str(a.checkout),*args],timeout=10)
    require(git('rev-parse','HEAD').decode().strip()==BASE,'exact checkout commit')
    require(git('rev-parse','HEAD^{tree}').decode().strip()==TREE,'exact checkout tree')
    audit({name:git('show','HEAD:tools/'+name) for name in EXPECTED},a.inputs,a.output)
