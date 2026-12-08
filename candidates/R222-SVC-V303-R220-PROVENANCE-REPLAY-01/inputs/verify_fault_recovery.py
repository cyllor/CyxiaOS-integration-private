#!/usr/bin/env python3
"""Development-only cold-OFF native EL0 fault and subsequent legal work."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HEAD = 'f641b27f0d7c5220d024fc4625fcd698b37c77ce'
TREE = 'd7cf6b0d8b5ef974f0dab96fc9edf8b8f7408b3d'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def terminal(pid, state, code, pages):
    return re.compile(rb'^USER pid=%d %s code=%d free_pages=%d fault=0x[0-9a-fA-F]+ far=0x[0-9a-fA-F]+\r?$' % (pid, state, code, pages), re.M)

def final(raw):
    lines = raw.splitlines()
    expected = [terminal(2, b'Fault', 139, 56), terminal(3, b'Exited', 0, 64)]
    actual = [line for line in lines if re.match(rb'^USER pid=\d+ (Fault|Exited|Killed|Timeout) code=', line)]
    require(len(actual) == 2 and all(p.fullmatch(l) for p,l in zip(expected, actual)), 'terminal identity/order/credit mismatch')
    markers = [b'NATIVE_SERVICE_ALIVE private-memory=PASS', actual[0], b'USER pid=1 killed; pages reclaimed', b'POSIX EL0 C program: PASS', actual[1], b'hello from EL0']
    require(all(lines.count(m) == 1 for m in markers), 'missing or duplicate marker')
    require([lines.index(m) for m in markers] == sorted(lines.index(m) for m in markers), 'incorrect marker order')
    require(not any(x in raw for x in (b'FAIL panic', b'FAIL unexpected exception', b'NATIVE_SERVICE_CHECK_FAILED', b'NATIVE_SERVICE_PANIC', b'POSIX CHECK FAILED', b'USER start failed:', b'USER kill failed:')), 'unexpected failure marker')

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, required=True)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--qemu', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    repo = args.repo.resolve()
    def git(*argv):
        return subprocess.check_output(['git','-C',str(repo),*argv], text=True).strip()
    require(git('rev-parse','HEAD') == HEAD and git('rev-parse','HEAD^{tree}') == TREE, 'wrong source identity')
    require(not git('status','--porcelain','--untracked-files=no'), 'tracked source dirty')
    sys.path.insert(0, str(repo/'tools'))
    import os_x86
    import x86_64 as pc
    import verify_v0302_x86 as v
    from native_session import DEFAULT_NATIVE_LOCK, idle_native_host, native_lease
    with native_lease(pc.prepare_native_lock(DEFAULT_NATIVE_LOCK)):
        idle_native_host()
        manifest = os_x86.validate_build(args.build)
        require(manifest.get('target') == 'x86_64-unknown-none' and manifest['features'] == ['os-runtime','v0302-candidate'] and manifest.get('profile') == 'dev' and manifest.get('control_plane') == 'off', 'wrong build configuration')
        binary = pc.executable(args.qemu)
        require('10.2.2' in pc.version(binary), 'wrong QEMU version')
        output = pc.fresh_output(args.output)
        disk = output/'scratch.raw'
        with disk.open('xb') as stream:
            stream.truncate(v.DISK_BYTES)
        def check(serial, result):
            at = serial.command('posix spawn idle')
            serial.wait_line(b'NATIVE_SERVICE_ALIVE private-memory=PASS', start=at)
            at = serial.command('posix spawn fault')
            serial.until(terminal(2,b'Fault',139,56), at)
            at = serial.command('posix kill 1')
            serial.wait_line(b'USER pid=1 killed; pages reclaimed', start=at)
            at = serial.command('posix run demo')
            serial.wait_line(v.POSIX_OK, start=at)
            serial.until(terminal(3,b'Exited',0,64), at)
            serial.until(v.FILE_CONTENTS, serial.command('cat /posix-result'))
        def final_check(raw, result):
            final(raw)
        result = v.execute(binary,args.build/'boot.bin',output/'guest',4,disk,45,check,control_plane='off',final_check=final_check)
        os_x86.validate_build(args.build)
        pc.write_json(output/'summary.json',dict(scope='native EL0 fault recovery; not permission/lease failure injection',proof_class='RUNTIME_QEMU',formal_verdict=False,checkout=HEAD,tree=TREE,manifest=manifest,qemu_sha256=pc.sha(binary),qemu_version=pc.version(binary),verifier_sha256=pc.sha(__file__),inherited_verifier_sha256=pc.sha(v.__file__),run=result))
        return int(result['status'] != 'PASS')

if __name__ == '__main__':
    raise SystemExit(main())
