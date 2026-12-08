#!/usr/bin/env python3
"""Supplemental R220/R222 terminal census; never a stand-alone Guest verdict."""
import argparse
import hashlib
import json
import re
from pathlib import Path

PROMPT = b'cyxia:/> '
CONTROL = b'CYXIA_CONTROL_PLANE enabled=false attachment=absent'
CANDIDATE = re.compile(rb'^\s*USER\s+pid\s*=\s*\d+\s+(?:fault|exited|killed|timeout)\b', re.I)
EXPECTED = [
    re.compile(rb'USER pid=2 Fault code=139 free_pages=56 fault=0x[0-9a-fA-F]+ far=0x[0-9a-fA-F]+'),
    re.compile(rb'USER pid=1 killed; pages reclaimed'),
    re.compile(rb'USER pid=3 Exited code=0 free_pages=64 fault=0x0 far=0x0'),
]

def check(raw):
    parts = raw.split(b'\n')
    if not PROMPT.startswith(parts[-1]):
        raise ValueError('unterminated non-prompt UART record')
    lines = [x.removesuffix(b'\r') for x in parts[:-1]]
    control = [x for x in lines if b'CYXIA_CONTROL_PLANE' in x]
    if control != [CONTROL]:
        raise ValueError('expected exactly one complete cold OFF control record')
    terminals = [x for x in lines if CANDIDATE.match(x)]
    if len(terminals) != len(EXPECTED) or not all(p.fullmatch(x) for p, x in zip(EXPECTED, terminals)):
        raise ValueError('unexpected, malformed, missing or misordered terminal record')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('uart', type=Path)
    p.add_argument('expected_sha256')
    a = p.parse_args()
    raw = a.uart.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    try:
        if sha != a.expected_sha256:
            raise ValueError('UART digest mismatch')
        check(raw)
        outcome, reason = 'ACCEPT', None
    except ValueError as e:
        outcome, reason = 'REJECT', str(e)
    print(json.dumps(dict(kind='AUXILIARY_TERMINAL_CENSUS', outcome=outcome, reason=reason, uart_sha256=sha, formal_verdict=False, new_guest=False, requires_original_r220_r222=True)))
    return int(outcome != 'ACCEPT')

if __name__ == '__main__':
    raise SystemExit(main())
