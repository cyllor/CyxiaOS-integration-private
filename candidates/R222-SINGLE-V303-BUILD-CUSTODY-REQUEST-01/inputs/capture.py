#!/usr/bin/env python3
"""Coordinator-reviewed post-build custody only; no build, upload, or verdict."""
import hashlib, json, os, re, shutil, struct, subprocess, sys
from pathlib import Path

HEAD='6c3899fc0e9536d385507f19fbfa556a02b74888'
TREE='04ede22f0c69dce07ea69b1fbb858858ecb50cd1'
N=Path('artifacts/v0302-native')
X=Path('artifacts/v0302-x86')

def need(ok,msg):
    if not ok: raise ValueError(msg)
def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def command(*args): return subprocess.check_output(args,text=True).strip()
def receipt(text, paths):
    rows={}
    for line in text.splitlines():
        m=re.fullmatch(r'([0-9a-f]{64})  (.+)',line)
        need(m is not None,'bad checksum row')
        h,p=m.groups(); need(p not in rows,'duplicate receipt path'); rows[p]=h
    need(set(rows)==set(paths),'unexpected receipt paths')
    return rows

def elf(p,h,machine):
    need(re.fullmatch(r'[0-9a-f]{64}',h) is not None,'bad digest')
    need(p.is_file() and not p.is_symlink() and digest(p)==h,'ELF receipt mismatch: '+str(p))
    with p.open('rb') as f: b=f.read(64)
    need(len(b)==64 and b[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',b,18)[0]==machine,'wrong ELF architecture')

def copy(p,d):
    need(p.is_file() and not p.is_symlink(),'not regular source: '+str(p))
    d.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(p,d)

def main():
    need(len(sys.argv)==2 and sys.argv[1] in ('arm','x86','echo'),'usage: capture.py arm|x86|echo')
    mode=sys.argv[1]; os.chdir(os.environ['GITHUB_WORKSPACE'])
    repo=Path.cwd().resolve(); temp=Path(os.environ['RUNNER_TEMP']).resolve()
    need(not temp.is_relative_to(repo),'runner temp must be outside checkout')
    need(command('git','rev-parse','HEAD')==HEAD and command('git','rev-parse','HEAD^{tree}')==TREE,'source changed; rebind request')
    for flags in [[],['--cached']]: subprocess.run(['git','diff','--quiet',*flags],check=True)
    need((N/'source.txt').read_text().splitlines()==[HEAD,TREE],'build source receipt mismatch')
    rust=command('rustc','-vV'); cargo=command('cargo','-V')
    need('release: 1.95.0' in rust.splitlines() and cargo.startswith('cargo 1.95.0 '),'wrong toolchain')
    if mode=='arm':
        root=Path('target/aarch64-unknown-none-softfloat/debug'); paths=[root/'cyxia-kernel']
        rec=N/'aarch64-elf.sha256'; log=N/'aarch64-build.log'; machine=183
        rows=receipt(rec.read_text(),[str(p) for p in paths]); names=['kernel.elf']
    elif mode=='echo':
        root=Path('target/aarch64-unknown-none/release'); paths=[root/('cyxia-'+n) for n in ('local-echo','echo-signer','echo-ingress')]
        rec=N/'local-echo-elf.sha256'; log=N/'local-echo-build.log'; machine=183
        rows=receipt(rec.read_text(),[str(p) for p in paths]); names=[p.name+'.elf' for p in paths]
    else:
        rec=X/'build-manifest.json'; log=X/'build.log'; m=json.loads(rec.read_text()); a=m['build_argv']
        need(m['target']=='x86_64-unknown-none' and m['profile']=='dev' and m['features']==['os-runtime','v0302-candidate'],'wrong x86 profile')
        need('--no-default-features' in a and a[a.index('--features')+1]=='os-runtime,v0302-candidate' and a[a.index('--target')+1]==m['target'],'wrong x86 argv')
        root=Path(m['cache']['effective']).resolve()/m['target']/'debug'
        need(root.is_relative_to((repo/'target/x86-os').resolve()),'wrong x86 cache root')
        paths=[X/'kernel.elf']; rows={str(paths[0]):m['artifacts']['kernel.elf']}; names=['kernel.elf']; machine=62
    root=root.resolve(); need(root.is_dir() and root.is_relative_to((repo/'target').resolve()),'invalid dep-info root')
    for p in paths: elf(p,rows[str(p)],machine)
    dep=sorted(p for p in root.rglob('*.d') if p.is_file())
    need(bool(dep) and len(dep)<=20000 and sum(p.stat().st_size for p in dep)<=128*1024*1024,'dep-info missing or resource bound exceeded')
    out=temp/'r222-single-capture'/mode; out.mkdir(parents=True,exist_ok=False)
    for p,name in zip(paths,names):
        dst=out/'elf'/name; copy(p,dst); elf(dst,rows[str(p)],machine)
        (out/(name+'.readelf.txt')).write_text(command('readelf','-h','-Ws',str(dst))+'\n')
    for p in dep:
        need(p.resolve().is_relative_to(root),'dep-info escaped target root'); copy(p,out/'dep-info'/p.relative_to(root))
    for p in [rec,log,N/'source.txt']: copy(p,out/'receipts'/p.name)
    (out/'rustc.txt').write_text(rust+'\n'); (out/'cargo.txt').write_text(cargo+'\n')
    (out/'readelf-version.txt').write_text(command('readelf','--version')+'\n')
    result=dict(head=HEAD,tree=TREE,mode=mode,run=os.environ.get('GITHUB_RUN_ID'),attempt=os.environ.get('GITHUB_RUN_ATTEMPT'),job=os.environ.get('GITHUB_JOB'),elf_receipts=rows,dep_info_count=len(dep),compiler_unit_binding='UNKNOWN',compiler_closure='UNKNOWN',native_guest='NOT_RUN',formal_verdict='NOT_RUN')
    (out/'capture.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    (out/'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.relative_to(out)}\n' for p in sorted(out.rglob('*')) if p.is_file()))
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__': main()
