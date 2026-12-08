#!/usr/bin/env python3
"""Auxiliary only: fixed input chunks, no Guest execution or production changes."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace

BLOB = 'e870ae90a049f4c1578fa98881fecd6c99309466'
HEADER = b'AI_SYSTEM schema=1 architecture=x86_64 cpus=1 ram_bytes=1073201152 models=local_integer full_contract=false'
OBJECTS = b'OFD_OBJECTS live=0 references=0 retired=0 capacity=128 epolls=0 watches=0 fd_refs=0 staged_refs=0 inflight_refs=0 staged_messages=0 inflight_messages=0 inotify_instances=0 inotify_watches=0 inotify_events=0'
COUNTERS = b' requests=0 proposals=0 approved=0 denied=0 capacity=0 invalid=0 failed=0 committed=0 granted=0 released=0 grant_units=0 release_units=0 ai=0 guard=0 cancelled=0 enters=0 returns=0 elapsed_ms=0 last_model=0 last_errno=0'
MESSAGES = b'AI_DOMAIN name=ancillary_messages' + COUNTERS
REFERENCES = b'AI_DOMAIN name=ancillary_references' + COUNTERS
END = b'AI_SYSTEM_END'

def require(ok, message):
    if not ok:
        raise ValueError(message)

class Console:
    def __init__(self, lines):
        # A single receive chunk may extend past the first end marker.
        self.raw = b'old command\n' + b'\r\n'.join(lines) + b'\r\n'
    def command(self, cmd):
        assert cmd == 'ai system'
        return len(b'old command\n')
    def until(self, pattern, at):
        match = re.search(pattern, self.raw[at:], re.MULTILINE)
        if match is None:
            raise TimeoutError('synthetic missing end')
        return match

def main():
    p = argparse.ArgumentParser()
    p.add_argument('source', type=Path)
    a = p.parse_args()
    raw = a.source.read_bytes()
    blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    require(blob == BLOB, 'unexpected source blob: ' + blob)
    node = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == 'rights_snapshot')
    env = {'re': re, 'pc': SimpleNamespace(require=require)}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(a.source), 'exec'), env)
    cases = [
        ('valid_complete', True, [HEADER, MESSAGES, REFERENCES, OBJECTS, END]),
        ('valid_unrelated_suffix', True, [HEADER, MESSAGES, REFERENCES, OBJECTS, END, b'cyxia:/> ']),
        ('objects_after_end', False, [HEADER, MESSAGES, REFERENCES, END, OBJECTS]),
        ('messages_after_end', False, [HEADER, REFERENCES, OBJECTS, END, MESSAGES]),
        ('references_after_end', False, [HEADER, MESSAGES, OBJECTS, END, REFERENCES]),
        ('all_rows_after_end', False, [HEADER, END, MESSAGES, REFERENCES, OBJECTS]),
        ('missing_objects', False, [HEADER, MESSAGES, REFERENCES, END]),
        ('duplicate_objects_inside', False, [HEADER, MESSAGES, REFERENCES, OBJECTS, OBJECTS, END]),
    ]
    mismatches = 0
    print('source_blob=' + blob + ' sha256=' + hashlib.sha256(raw).hexdigest())
    for name, expected, lines in cases:
        try:
            env['rights_snapshot'](Console(lines))
            accepted, error = True, None
        except (ValueError, TimeoutError) as e:
            accepted, error = False, str(e)
        mismatches += accepted != expected
        print(json.dumps(dict(case=name, expected_accept=expected, accepted=accepted, error=error), sort_keys=True))
    print(f'assertion_mismatches={mismatches}/{len(cases)}')
    return int(mismatches != 0)

if __name__ == '__main__':
    raise SystemExit(main())
