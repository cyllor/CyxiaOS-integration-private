#!/usr/bin/env python3
"""Read-only synthetic QMP response characterization; not a Guest test."""
import argparse, ast, hashlib, json, re, subprocess
from pathlib import Path

HEAD = 'e4b3e6fe4312ca62be312966eca81dadcffadf99'
TREE = 'b8d7f5dca136b12c97fd28b9b6aa493e8ba5fe2d'
BLOB = '7bff7b5824209e749705c387c0db6c3a63409c6b'
PATH = 'tools/verify_v020_panic_stop.py'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def load(repo, excerpt):
    if excerpt:
        raw = excerpt.read_bytes()
        identity = 'REMOTE_LINE_EXCERPT_TRANSCRIBED'
    else:
        require(git(repo, 'rev-parse', 'HEAD').decode().strip() == HEAD, 'checkout mismatch')
        require(git(repo, 'rev-parse', 'HEAD^{tree}').decode().strip() == TREE, 'tree mismatch')
        raw = git(repo, 'show', HEAD + ':' + PATH)
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(blob == BLOB, 'source blob mismatch')
        require((repo / PATH).read_bytes() == raw, 'worktree preimage mismatch')
        identity = 'EXACT_GIT_SOURCE'
    tree = ast.parse(raw)
    names = {'read_mmio32', 'validate_device_registers'}
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    require(len(funcs) == 2 and {n.name for n in funcs} == names, 'function identity mismatch')
    env = {'re': re, 'require': require}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), PATH, 'exec'), env)
    return env, identity, hashlib.sha256(raw).hexdigest()


class FakeQmp:
    def __init__(self, replies):
        self.replies = list(replies)
        self.trace = []

    def execute(self, command, args):
        addr, reply = self.replies.pop(0)
        require(command == 'human-monitor-command' and args == {'command-line': f'xp /1wx {addr:#x}'}, 'unexpected command')
        self.trace.append({'requested': addr, 'reply': reply})
        return reply


def observe(env, name, mismatch, stopped=True, bad_value=False, malformed=False):
    # Synthetic registered MMIO identities; no real QEMU response is fabricated.
    rows = [{'mmio_pa': a, 'device_id': i} for a, i in [(0x0a001000, 1), (0x0a002000, 2), (0x0a003000, 4)]]
    replies = []
    for row in rows:
        for off, val in zip((8, 0x70, 0x44), (row['device_id'], 0 if stopped else 15, 0 if stopped else 1)):
            address = row['mmio_pa'] + off
            shown = address + (0x10000 if mismatch else 0)
            value = val ^ (1 if bad_value and off == 0x70 else 0)
            reply = f'{shown:016x}: 0x{value:08x}\n'
            if malformed and not replies:
                reply = 'not a memory response'
            replies.append((address, reply))
    qmp = FakeQmp(replies)
    error = None
    try:
        env['validate_device_registers'](qmp, {'expected_mask': 15, 'confirmed_mask': 15 if stopped else 7}, rows)
        accepted = True
    except ValueError as exc:
        accepted, error = False, str(exc)
    return {'case': name, 'accepted': accepted, 'expected_strict_accept': not (mismatch or bad_value or malformed), 'error': error, 'trace': qmp.trace, 'rows': rows}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--excerpt', type=Path)
    a = p.parse_args()
    env, identity, digest = load(a.repo, a.excerpt)
    cases = [observe(env, 'stopped_correct_address', False), observe(env, 'stopped_wrong_address', True), observe(env, 'unconfirmed_correct_address', False, False), observe(env, 'unconfirmed_wrong_address', True, False), observe(env, 'wrong_value', False, bad_value=True), observe(env, 'malformed_reply', False, malformed=True)]
    expected = [True, True, True, True, False, False]
    reproduced = [r['accepted'] for r in cases] == expected
    print(json.dumps({'source_identity': identity, 'source_sha256': digest, 'expected_head': HEAD, 'expected_tree': TREE, 'expected_blob': BLOB, 'proof_class': 'HOST_SYNTHETIC_CHARACTERIZATION', 'guest_execution': False, 'formal_verdict': False, 'reproduced': reproduced, 'strict_address_binding_violations': [r['case'] for r in cases if r['accepted'] and not r['expected_strict_accept']], 'cases': cases}, indent=2))
    return 0 if reproduced else 1


if __name__ == '__main__':
    raise SystemExit(main())
