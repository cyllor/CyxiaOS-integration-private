#!/usr/bin/env python3
"""Bounded QEMU TCG trap diagnostic, no production patch or formal verdict."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import time

CHECKOUT = 'ca4754fd7df4011a58ecf17a7e44ba687fe12993'
TREE = 'f881eb61de2690944ef787faeeb2774177acc524'
QEMU_COMMIT = 'f8ed81651e61d9c2166df6121ce2af0f44f06b3e'
LIMIT = 32 * 1024 * 1024
ENTRY = re.compile(rb'(?m)^\s*\d+: v=([0-9a-f]{2}) e=([0-9a-f]{4}) i=([01]) cpl=([0-3]) IP=([0-9a-f]{4}):([0-9a-f]+) pc=([0-9a-f]+) SP=([0-9a-f]{4}):([0-9a-f]+)(?: CR2=([0-9a-f]+))?', re.I)
RETURN = re.compile(rb'(?m)^lret new 0023:([0-9a-f]+) s=2 addend=0x0\s*$', re.I)


def inspect(raw, phase):
    if not 0 < len(raw) < LIMIT:
        raise ValueError('trace empty or exceeds bound')
    entries = [tuple(int(x, 16) if x is not None else None for x in m.groups()) for m in ENTRY.finditer(raw)]
    calls = [r for r in entries if r[:4] == (0x80, 0, 1, 3) and r[4] == 0x23 and r[7] == 0x1b]
    faults = [r for r in entries if r[:4] == (14, 6, 0, 3) and r[4] == 0x23 and r[7] == 0x1b and r[9] == 0]
    returns = [int(m.group(1), 16) for m in RETURN.finditer(raw)]
    if phase == 'fault':
        if not faults:
            raise ValueError('missing CPL3 null-write page fault e=0006 CR2=0')
    elif len(calls) < 2 or not returns:
        raise ValueError('missing repeated native INT80 entry or user IRET attempt')
    if any(r[0] in (8, 13, 14) and r[3] == 0 for r in entries):
        raise ValueError('CPL0 DF/GP/PF observed; retain raw trace')
    return dict(entries=len(entries), native_int80=len(calls), null_write_pf=len(faults), user_return_attempts=len(returns), sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))


def selftest():
    call = b'     1: v=80 e=0000 i=1 cpl=3 IP=0023:0000000000100050 pc=0000000000100050 SP=001b:0000000000200000 env->regs[R_EAX]=0000000000000004\n'
    ret = b'lret new 0023:0000000000100052 s=2 addend=0x0\n'
    pf = b'     2: v=0e e=0006 i=0 cpl=3 IP=0023:0000000000100080 pc=0000000000100080 SP=001b:0000000000200000 CR2=0000000000000000\n'
    inspect(call + ret + call, 'demo')
    inspect(pf, 'fault')
    rejects = [(call+ret, 'demo'), (call+call, 'demo'), (pf.replace(b'e=0006', b'e=0004'), 'fault'), (pf.replace(b'CR2=0000000000000000', b'CR2=0000000000001000'), 'fault'), (call+ret+call+pf.replace(b'cpl=3', b'cpl=0'), 'demo'), (b'', 'demo')]
    for raw, phase in rejects:
        try:
            inspect(raw, phase)
        except ValueError:
            continue
        raise RuntimeError('negative control accepted')
    print(json.dumps(dict(synthetic_accept=2, synthetic_reject=len(rejects), guest_executed=False, formal_verdict=False)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--build', type=Path)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--qemu-source', type=Path)
    a = ap.parse_args()
    if a.self_test:
        selftest()
        return
    if a.build is None or a.output is None:
        ap.error('--build and --output required')
    def git(*args):
        return subprocess.check_output(['git', *args], text=True).strip()
    if (git('rev-parse', 'HEAD'), git('rev-parse', 'HEAD^{tree}')) != (CHECKOUT, TREE):
        raise RuntimeError('source mismatch')
    qsrc = (a.qemu_source or (Path(os.environ['RUNNER_TEMP']) / 'qemu-source')).resolve(strict=True)
    if git('-C', str(qsrc), 'rev-parse', 'HEAD') != QEMU_COMMIT:
        raise RuntimeError('QEMU source mismatch')
    subprocess.run(['git','-C',str(qsrc),'diff','--quiet','HEAD'], check=True)
    qemu = qsrc / 'build/qemu-system-x86_64'
    os.environ['CYXIA_PINNED_QEMU_FIRMWARE'] = str(qsrc / 'pc-bios')
    if os.environ.get('RUSTUP_TOOLCHAIN') != '1.95.0':
        raise RuntimeError('runner must bind RUSTUP_TOOLCHAIN=1.95.0')
    sys.path.insert(0, str(Path.cwd()/'tools'))
    import os_x86
    import x86_64 as pc
    from native_session import DEFAULT_NATIVE_LOCK, idle_native_host, native_lease
    from storage import create_disk
    from verify_cdcf_pci_recovery import guest, require_pinned_qemu_version
    build = a.build.resolve(strict=True)
    out = a.output.resolve()
    if not re.fullmatch(r'[A-Za-z0-9_./-]+', str(out)):
        raise RuntimeError('unsafe HMP logfile path')
    out.mkdir(parents=True, exist_ok=False)
    receipt = dict(source_commit=CHECKOUT, source_tree=TREE, qemu_source=QEMU_COMMIT, status='UNKNOWN', formal_verdict=False, phases={}, run=os.environ.get('GITHUB_RUN_ID'), attempt=os.environ.get('GITHUB_RUN_ATTEMPT'))
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    def write():
        (out/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
    try:
        m = os_x86.validate_build(build)
        if m['control_plane'] != 'off' or set(m['features']) != {'os-runtime','graphics','v0302-candidate'}:
            raise RuntimeError('unexpected build profile')
        ident = pc.qemu_identity(str(qemu))
        require_pinned_qemu_version(ident['version'])
        receipt.update(qemu=ident, manifest_sha256=sha(build/'build-manifest.json'), elf_sha256=sha(build/'kernel.elf'), boot_sha256=sha(build/'boot.bin'))
        # Limit each output file, inherited by the disposable QEMU child. No host disks or network.
        _, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT if hard == resource.RLIM_INFINITY else min(hard, LIMIT), hard))
        with native_lease(DEFAULT_NATIVE_LOCK):
            idle_native_host()
            disk = create_disk(out/'blank.raw')
            with guest(out/'guest', build, disk, str(qemu)) as (console, qmp):
                if not re.search(rb'SYSTEM_CAPACITY[^\r\n]*\bcpus=4\s+dispatch_aps=3\b', console.raw):
                    raise RuntimeError('wrong CPU topology')
                def hmp(command):
                    answer = qmp.execute('human-monitor-command', {'command-line': command})
                    if answer.strip():
                        raise RuntimeError('HMP returned unexpected output: '+answer)
                def pause():
                    qmp.execute('stop')
                    if qmp.execute('query-status')['status'] != 'paused':
                        raise RuntimeError('not paused')
                for phase, command, marker, state, code in [('demo','posix run demo',b'C program: PASS','Exited',0), ('fault','posix run fault',None,'Fault',139), ('recovery','posix run preempt',b'REGISTERS PASS','Exited',0)]:
                    qmp.deadline = time.monotonic()+45
                    pause()
                    path = out/(phase+'.log')
                    hmp('logfile '+str(path))
                    hmp('log int,pcall')
                    qmp.execute('cont')
                    try:
                        at = console.program(command, marker, state=state, code=code)
                    finally:
                        pause()
                        hmp('log none')
                    qmp.execute('cont')
                    qmp.deadline = None
                    if not path.is_file() or path.stat().st_size >= LIMIT:
                        raise RuntimeError('missing or truncated trace')
                    receipt['phases'][phase] = dict(inspect(path.read_bytes(), phase), serial_offset=at, terminal=state, code=code)
                    write()
            receipt['qemu_exit'] = console.process.poll()
            if receipt['qemu_exit'] != 0:
                raise RuntimeError('QEMU did not exit cleanly')
        receipt['status'] = 'OBSERVED_SUBCASES'
    except Exception as e:
        receipt['error'] = repr(e)
        raise
    finally:
        write()


if __name__ == '__main__':
    main()
