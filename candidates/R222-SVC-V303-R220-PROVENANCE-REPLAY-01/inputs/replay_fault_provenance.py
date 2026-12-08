#!/usr/bin/env python3
"""Offline supplement to R220; no Guest launch, no production verdict."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import verify_fault_recovery as original


def need(ok, message):
    if not ok:
        raise ValueError(message)


def check(raw):
    original.final(raw)
    parts = raw.split(b'\n')
    need(b'cyxia:/> '.startswith(parts[-1]), 'incomplete UART record')
    lines = [x.removesuffix(b'\r') for x in parts[:-1]]
    need(not any(b'USER_ENTRY_ERROR' in x for x in lines), 'entry error')
    trace = re.compile(rb'USER_FAULT vector=(\d+) error=(0x[0-9a-fA-F]+) address=(0x[0-9a-fA-F]+) instruction=(0x[0-9a-fA-F]+)')
    hits = [(i, trace.fullmatch(x)) for i, x in enumerate(lines) if b'USER_FAULT' in x]
    need(len(hits) == 1 and hits[0][1] is not None, 'missing/duplicate/malformed fault trace')
    i, m = hits[0]
    vector, error, address, pc = (int(v, 0) for v in m.groups())
    need(vector == 14 and address == 0xffff800000100000 and pc != 0, 'wrong probe identity')
    need(error & 0x16 == 4, 'not user data read')
    j, = [j for j, x in enumerate(lines) if x.startswith(b'USER pid=2 Fault code=139 ')]
    t = re.fullmatch(rb'USER pid=2 Fault code=139 free_pages=56 fault=(0x[0-9a-fA-F]+) far=(0x[0-9a-fA-F]+)', lines[j])
    need(t is not None and tuple(int(v,0) for v in t.groups()) == (error,address), 'terminal mismatch')
    need(lines.index(b'NATIVE_SERVICE_ALIVE private-memory=PASS') < i < j, 'fault outside lifecycle window')
    need([x for x in lines if x.startswith(b'USER pid=3 Exited')] == [b'USER pid=3 Exited code=0 free_pages=64 fault=0x0 far=0x0'], 'demo exit fault fields')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('uart', type=Path)
    p.add_argument('expected_sha256')
    a = p.parse_args()
    raw = a.uart.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    try:
        need(sha == a.expected_sha256, 'UART digest mismatch')
        need(hashlib.sha256(Path(original.__file__).read_bytes()).hexdigest() == '98276ea9d4477af585110140811a1cc76291fd7b3937181d0c88f9a0253d01fb', 'original verifier mismatch')
        need(b'CYXIA_CONTROL_PLANE enabled=false attachment=absent' in raw.splitlines(), 'no cold OFF record')
        check(raw)
        outcome, reason = 'ACCEPT', None
    except ValueError as e:
        outcome, reason = 'REJECT', str(e)
    print(json.dumps(dict(kind='AUXILIARY_UART_REPLAY', uart_sha256=sha, outcome=outcome, reason=reason, formal_verdict=False, new_guest=False, attribution='bounded single-probe correlation; no PID in USER_FAULT')))
    return int(outcome != 'ACCEPT')


if __name__ == '__main__':
    raise SystemExit(main())
