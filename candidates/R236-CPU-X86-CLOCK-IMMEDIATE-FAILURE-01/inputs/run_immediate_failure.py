#!/usr/bin/env python3
"""Reuse exact R232/R233 artifacts; change only fault threshold, never production source."""
import argparse, hashlib, json, pathlib, struct, subprocess, sys, zipfile, zlib

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(data):
    return hashlib.sha256(data).hexdigest()

BACKEND = '799c265a12103a2aec1b2884f6bf080a6b742d01dbe0aa5ceb94336080842676'
GUEST = 'aace4f9092124458aa0fb94e3219b303d0c0ffa4b0e54f7c872eba6168ca2662'
QEMU = '2efcb4cf789c0b8bbe6c9cb9c1c299850bcc06a98e1f50ff08ef7826db246288'
BOOT = '187a6d88941b2ccabc769206bd02cc1650f0e9a0c9bda3270cbe5e7dad007cd4'
FIRMWARE = 'ae6f6aa973aaccc143f57aa960fb035fd9de4daee4ad0cd713322f8c259e7650'
BASE = 'a3d6c639cb2181c21a8cefc6c6ab1c60f5c9d140'
TREE = 'cf000a4cb4601f57aaa7611306e49225296849e6'
DIAG = 'e9543deb413c709e43ae4aacbd9ba909d19db69d'
EXPECTED = ['X86_BOOT_OK', 'PAGING_WX_OK', 'EXCEPTION_OK', 'FRAME_POOL_OK',
            'SHARED_CORE_OK', 'TIMER_IRQ_OK', 'X86_CLOCK_WRONG_CPU_REJECTED',
            'X86_CLOCK_CAPABILITY_REJECTED', 'USER_MODE_OK', 'X86_SELFTEST_OK']

def decode(raw):
    pos, seq, session, lines = 0, 1, None, []
    while pos < len(raw):
        need(len(raw)-pos >= 28, 'truncated frame')
        magic, ver, cpu, n, sid, serial = struct.unpack_from('<4sBBHQQ', raw, pos)
        need((magic,ver,cpu)==(b'CYX1',1,0) and n<=96 and sid>0 and serial==seq, 'frame identity')
        need(session is None or sid==session, 'session changed')
        session=sid
        end=pos+28+n
        need(end<=len(raw), 'truncated payload')
        need(zlib.crc32(raw[pos:end-4])==struct.unpack_from('<I',raw,end-4)[0], 'CRC')
        lines.append(raw[pos+24:end-4].decode('ascii'))
        pos,seq=end,seq+1
    return lines

def check_inputs(backend, guest):
    need(digest(backend.read_bytes())==BACKEND,'R232 archive digest')
    need(digest(guest.read_bytes())==GUEST,'R233 archive digest')
    with zipfile.ZipFile(backend) as b, zipfile.ZipFile(guest) as g:
        q=b.read('qemu-system-x86_64'); boot=g.read('build/boot.bin')
        need(digest(q)==QEMU and digest(boot)==BOOT,'actual binary digest')
        need(g.read('source.txt').decode().split()==[BASE,TREE], 'source identity')
        need(g.read('instrumented-tree.txt').decode().strip()==DIAG,'diagnostic tree')
        need(g.read('firmware.sha256').decode().split()[0]==FIRMWARE,'firmware receipt')
        need(decode(g.read('single/serial.raw'))==EXPECTED,'historical negative fixture')
        need(int(g.read('single/exit.txt'))==33,'historical exit')
        argv=json.loads(g.read('multi/argv.json'))
        need(argv[argv.index('-cpu')+1]=='qemu64' and argv[argv.index('-accel')+1]=='tcg,thread=multi' and argv[argv.index('-smp')+1]=='1','baseline launch')
    return q,boot,argv

def main():
    p=argparse.ArgumentParser()
    for name in ('backend','guest','firmware-dir','output','native-lock'):
        p.add_argument('--'+name,type=pathlib.Path)
    p.add_argument('--preflight-only',action='store_true')
    a=p.parse_args(); q,boot,argv=check_inputs(a.backend,a.guest)
    if a.preflight_only:
        print('INPUTS_BOUND_ONLY_NOT_RUN'); return
    need(a.firmware_dir is not None and a.output is not None and a.native_lock is not None,'runner paths')
    need(digest((a.firmware_dir/'bios-256k.bin').read_bytes())==FIRMWARE,'firmware bytes')
    repo=pathlib.Path.cwd(); git=lambda *v: subprocess.check_output(['git',*v],text=True).strip()
    need(git('rev-parse','HEAD')==BASE and git('rev-parse','HEAD^{tree}')==TREE,'checkout')
    need(not git('status','--porcelain','--untracked-files=no'),'tracked tree dirty')
    sys.path.insert(0,str(repo/'tools'))
    from native_session import native_lease, idle_native_host
    out=a.output.resolve(); out.mkdir(parents=True,exist_ok=False)
    qb=out/'qemu-system-x86_64'; qb.write_bytes(q); qb.chmod(0o700)
    image=out/'boot.bin'; image.write_bytes(boot)
    argv[0]=str(qb); argv[argv.index('-L')+1]=str(a.firmware_dir.resolve()); argv[argv.index('-kernel')+1]=str(image)
    argv[argv.index('-cpu')+1]='qemu64,cyxia-exec-fail-after-ns=0'
    (out/'argv.json').write_text(json.dumps(argv,indent=2)+'\n')
    (out/'identity.json').write_text(json.dumps({'base':BASE,'tree':TREE,'diagnostic_tree':DIAG,'backend_archive':BACKEND,'guest_archive':GUEST,'qemu':QEMU,'boot':BOOT,'firmware':FIRMWARE,'expected_qemu_exit':33},indent=2)+'\n')
    a.native_lock.parent.mkdir(parents=True,exist_ok=True)
    with native_lease(a.native_lock):
        idle_native_host()
        with (out/'serial.raw').open('wb') as serial, (out/'stderr.log').open('wb') as stderr:
            try:
                proc=subprocess.run(argv,stdout=serial,stderr=stderr,timeout=45,check=False)
            except subprocess.TimeoutExpired:
                (out/'exit.json').write_text('{"qemu_exit":null,"timeout":true}\n'); raise
        (out/'exit.json').write_text(json.dumps({'qemu_exit':proc.returncode,'timeout':False})+'\n')
    lines=decode((out/'serial.raw').read_bytes())
    (out/'frames.json').write_text(json.dumps(lines,indent=2)+'\n')
    need(proc.returncode==33,'debug exit'); need(lines==EXPECTED,'capability refusal or terminal evidence mismatch')
    need(not (out/'stderr.log').stat().st_size,'unexpected stderr')
    print('IMMEDIATE_CAPABILITY_REJECTION_DIAGNOSTIC_ONLY')

if __name__=='__main__':
    main()
