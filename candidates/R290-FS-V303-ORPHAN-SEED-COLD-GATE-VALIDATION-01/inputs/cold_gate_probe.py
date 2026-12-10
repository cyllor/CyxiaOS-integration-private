#!/usr/bin/env python3
"""Proposed read-only product diagnostic. Mutates only two new disposable disk copies."""
import argparse, hashlib, json, re, struct, subprocess, sys, zipfile, zlib
from pathlib import Path
HEAD='474e9f83568b3282eb35ba51d0e1ec1b75082cdc'
TREE='804d2ad261df5c28298a49b54888c6a564f48ce2'
ARCHIVE='f36d2bfd70e281759bae1bb02dbfeefc4059525d317d4b971d0e36dd60912ec1'
ORPHAN='07ada2fa58d2728a52e6da02607df23f71bee2cd81136f1029f16941dbc0b6e7'
BUILD={'build-manifest.json':'6a6e49266ecdfb28ab8a1bb1452de9fb7ed181e16703450a6deeaad7b91b5044','kernel.elf':'04fc48d0d23bd46b8268f82990ed328290789ad0651b0fd4c1774e8a0feb1056','boot.bin':'04f670598a90d7412b775afab5f3ed6bdc8177fbb1bada6be32a84c0792ace44'}
QEMU='395dc7cd0b8078980b508fe379165c2f8e66a63d4a2a5cce0070957cb62b84b5'; BIOS='ae6f6aa973aaccc143f57aa960fb035fd9de4daee4ad0cd713322f8c259e7650'
SIZE=2097152; SLOT=768*512; OLD=b'cdcf-prior-committed'; NEW=b'r289-fresh-probe'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def need(ok,msg):
    if not ok: raise ValueError(msg)
def input_media(archive):
    need(archive.stat().st_size==949819 and sha(archive.read_bytes())==ARCHIVE,'original artifact identity')
    with zipfile.ZipFile(archive) as z:
        need(len(z.namelist())==len(set(z.namelist()))==237 and z.testzip() is None,'original ZIP')
        raw=z.read('cdcf/x86-off/media-cut/committed.raw');su=json.loads(z.read('cdcf/x86-off/media-cut/summary.json'));uart=z.read('cdcf/x86-off/media-cut/seed/serial.raw')
        need(su['status']=='FAIL' and su['seed_image_observed']['sha256']==ORPHAN and b'STORAGE_RECOVERY operation=Flush result=unknown' in uart and b'STORAGE_DURABLE generation=1 ' not in uart,'original UNKNOWN')
        need(len(raw)==SIZE and sha(raw)==ORPHAN and raw[:512]==raw[SLOT:SLOT+512]==bytes(512) and OLD in raw[512:1024],'orphan media identity')
        return raw

def classify(raw,initial,marker,before,after,returncode):
    """Classifies only the new scratch checkpoint; not original UNKNOWN or formal verdict."""
    if returncode != 0: return 'UNKNOWN_CLEANUP'
    if marker=='reject': return 'REJECTED_UNCHANGED' if raw==initial and before==after else 'INCONSISTENT_REJECTION'
    if marker!='durable': return 'UNKNOWN_CHECKPOINT'
    h=raw[:512];fmt,sector,gen,length,crc=struct.unpack_from('<IIQII',h,8);p=raw[512:512+length]
    delta={k:after[k]-before[k] for k in before}
    valid=(len(raw)==SIZE and h[:8]==b'CYXSNAP1' and (fmt,sector,gen)==(1,512,1) and 0<length<=SLOT-512 and not any(h[32:508]) and zlib.crc32(h[:508])==int.from_bytes(h[508:],'little') and zlib.crc32(p)==crc and NEW in p and OLD not in p and raw[SLOT:]==initial[SLOT:])
    expected=dict(rd_operations=0,wr_operations=(length+511)//512+1,wr_bytes=((length+511)//512+1)*512,flush_operations=2,failed_rd_operations=0,failed_wr_operations=0,failed_flush_operations=0)
    return 'NEW_DURABLE_G1' if valid and delta==expected else 'INCONSISTENT_DURABLE'

def observe_case(out,build,qemu,initial):
    from verify_cdcf_pci_recovery import guest,stats
    import os_smoke
    out.mkdir();disk=out/'scratch.raw';disk.write_bytes(initial);r=dict(input_sha256=sha(initial),outcome='UNKNOWN',original_flush='UNKNOWN');console=None;marker=None;before=after=None
    try:
        with guest(out/'guest',build,disk,qemu) as (console,qmp):
            console.until(rb'STORAGE_EMPTY BOOTSTRAP; explicit checkpoint required')
            r['boot_stats']=stats(qmp)
            need(r['boot_stats']['rd_operations']==2 and all(v==0 for k,v in r['boot_stats'].items() if k!='rd_operations'),'boot did unexpected IO')
            start=len(console.raw);console.commands.append(dict(command='cat /cdcf-state',serial_offset=start));console.sock.sendall(b'cat /cdcf-state\r');console.until(os_smoke.PROMPT,start)
            window=bytes(console.raw[start:]);need(len(re.findall(rb'^error: NotFound\r?$',window,re.M))==1 and OLD not in window,'old payload exposed or absent-file result missing')
            need(not any(x in console.raw for x in (b'STORAGE_RECOVERED',b'STORAGE_DURABLE',b'STORAGE_CHECKPOINT_BEGIN')),'unexpected earlier durable event')
            r['before_ram_write']=stats(qmp);need(r['before_ram_write']==r['boot_stats'],'old payload query used IO')
            console.command('write /r289-new '+NEW.decode());console.command('cat /r289-new',[b'^'+NEW+rb'\r?$']);before=stats(qmp);r['before_checkpoint']=before;need(before==r['boot_stats'],'RAM write used disk before checkpoint')
            start=console.command('storage checkpoint');m=console.until(rb'STORAGE_CHECKPOINT_REJECT[^\r\n]*|STORAGE_DURABLE generation=1 slot=0 bytes=[1-9]\d* flushes=2 MECHANISM|STORAGE_RECOVERY operation=Flush result=unknown',start);s=m.group(0);r['marker']=s.decode();marker='reject' if s.startswith(b'STORAGE_CHECKPOINT_REJECT') else 'durable' if s.startswith(b'STORAGE_DURABLE') else 'unknown';after=stats(qmp);r['after_checkpoint']=after
        r['process_exit']=console.process.returncode
        r['outcome']=classify(disk.read_bytes(),initial,marker,before,after,r['process_exit'])
    except Exception as e:
        r['error']=f'{type(e).__name__}: {e}';r['process_exit']=None if console is None else console.process.returncode
    finally:
        r['observed_copy_sha256']=sha(disk.read_bytes());(out/'summary.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
    return r

def runtime(args,raw):
    import os_x86,x86_64 as pc
    from native_session import DEFAULT_NATIVE_LOCK,idle_native_host,native_lease
    from verify_cdcf_pci_recovery import require_pinned_qemu_version
    git=lambda *a:subprocess.check_output(['git',*a],text=True).strip()
    need(git('rev-parse','HEAD')==HEAD and git('rev-parse','HEAD^{tree}')==TREE and not git('status','--porcelain','--untracked-files=no'),'exact clean tracked checkout')
    build=args.build.resolve(strict=True);m=os_x86.validate_build(build);need(m['profile']=='release' and m['control_plane']=='off' and m['features']==['os-runtime','graphics'],'build configuration')
    for path,d in BUILD.items():need(sha((build/path).read_bytes())==d,'build identity '+path)
    qemu=pc.executable(args.qemu);identity=pc.qemu_identity(qemu);require_pinned_qemu_version(identity['version']);need(identity['sha256']==QEMU and identity['firmware']['bios256_sha256']==BIOS,'QEMU/BIOS identity')
    out=args.output.resolve();need(not out.is_relative_to(Path(git('rev-parse','--show-toplevel')).resolve()),'output must be outside product checkout');out.mkdir(parents=True,exist_ok=False)
    r=dict(checkout=HEAD,tree=TREE,original_flush='UNKNOWN',status='UNKNOWN',formal_verdict=False,physical_power_loss_verified=False,qemu=identity)
    try:
        with native_lease(DEFAULT_NATIVE_LOCK):
            idle_native_host();r['blank']=observe_case(out/'blank',build,qemu,bytes(SIZE));r['orphan']=observe_case(out/'orphan',build,qemu,raw)
        need(sha(args.archive.read_bytes())==ARCHIVE,'source archive changed')
        if r['blank']['outcome']=='NEW_DURABLE_G1':
            if r['orphan']['outcome']=='REJECTED_UNCHANGED':r['status']='OBSERVED_GATE_REJECTION'
            elif r['orphan']['outcome']=='NEW_DURABLE_G1':r['status']='OBSERVED_NEW_ADMISSION_ON_ORPHAN'
    finally:(out/'summary.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
    return 0 if r['status']=='OBSERVED_GATE_REJECTION' else 1 if r['status']=='OBSERVED_NEW_ADMISSION_ON_ORPHAN' else 2
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);p.add_argument('--build',type=Path);p.add_argument('--qemu');p.add_argument('--output',type=Path);a=p.parse_args();raw=input_media(a.archive)
    if any((a.build,a.qemu,a.output)):
        need(all((a.build,a.qemu,a.output)),'all runtime arguments required');sys.exit(runtime(a,raw))
    print(json.dumps(dict(classification='AUXILIARY_ONLY',input_sha256=sha(raw),bytes=len(raw),guest='NOT_RUN'),sort_keys=True))
