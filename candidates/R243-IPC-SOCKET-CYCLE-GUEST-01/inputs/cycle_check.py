#!/usr/bin/env python3
"""Read-only validation request helper. Prepare only an isolated disposable checkout."""
import hashlib, json, re, shutil, subprocess, sys, zipfile
from pathlib import Path

HEAD = 'f5be6f1036f5e84fec1766994f09cae052dec847'
BASE_TREE = 'eef0f5348c58661125833406f286b457bdbf5b7e'
TEST_TREE = '6c71bbe1adc4003b044efccb2158dc6b358d95a6'
ARCHIVE = 'a9b2860c1f8d1a91abede940acd8d2d46ddf0b1307ef0a58c260b501e1772393'
PATCH = '930511a5e120f0187add48883d02400fbfcefbaa9c6009f399ba24ade8c75e7e'
FILES = ['tools/os_signal_restart.py', 'tools/os_smoke.py', 'tools/run_qemu.py', 'tools/test_os_signal_restart.py']
BLOBS = {'user/ported/socket_rights_probe.c':'eab65c9bb8707154c2f864f9638f2042fa9e8ef6',
         'user/ported/cyxia_spawn.h':'9e0b6c35365b21b92ca71be3f97d06e13b078f64',
         'tools/os_socket_rights_probe.py':'273daf3eeb77cc749ead50e78c5bdde772aa4f53'}
CHECKS = 'INFLIGHT ROUNDTRIP RELEASE CREATOR_EXIT SELF_CYCLE CROSS_CYCLE ROOTED_CYCLE SHUTDOWN_CHAIN TRUNCATION CANCELLED_SEND'.split()
OBJECTS = 'live references capacity epolls watches fd_refs staged_refs inflight_refs staged_messages inflight_messages'.split()

def need(ok, why):
    if not ok: raise ValueError(why)

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()

def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], timeout=30).decode().strip()

def identity(root, tree):
    need(git(root, 'rev-parse', 'HEAD') == HEAD, 'checkout HEAD')
    need(git(root, 'rev-parse', 'HEAD^{tree}') == BASE_TREE, 'checkout tree')
    need(git(root, 'write-tree') == tree, 'index tree')
    need(not git(root, 'diff', '--name-only'), 'unstaged tracked changes')
    for name, blob in BLOBS.items(): need(git(root, 'hash-object', name) == blob, name)

def patch_bytes(archive):
    need(archive.stat().st_size == 1675346 and sha(archive) == ARCHIVE, 'original artifact identity')
    with zipfile.ZipFile(archive) as z:
        need(len(z.namelist()) == len(set(z.namelist())) == 44 and z.testzip() is None, 'ZIP integrity')
        patch = z.read('scm-rights-diagnostic/combined.patch')
        need(len(patch) == 28953 and hashlib.sha256(patch).hexdigest() == PATCH, 'patch identity')
        need(z.read('scm-rights-diagnostic/tested-tree.txt').decode().strip() == TEST_TREE, 'prior tested tree')
    return patch

def prepare(root, archive):
    identity(root, BASE_TREE)
    need(not git(root, 'status', '--porcelain'), 'checkout not clean')
    patch = patch_bytes(archive)
    for check in (['--check'], []):
        subprocess.run(['git', '-C', str(root), 'apply', '--index', *check, '-'], input=patch, check=True, timeout=30)
    identity(root, TEST_TREE)
    need(git(root, 'diff', '--cached', '--name-only').splitlines() == FILES, 'candidate scope')
    print(json.dumps({'checkout':HEAD, 'checkout_tree':BASE_TREE, 'tested_tree':TEST_TREE, 'patch_sha256':PATCH}))

def link(root, sdk, catalog):
    identity(root, TEST_TREE)
    sys.path.insert(0, str(root/'tools'))
    import os_x86
    need(not catalog.exists() and not catalog.is_relative_to(sdk) and not sdk.is_relative_to(catalog), 'isolated catalog')
    original = os_x86.catalog_inputs(sdk)
    need('socket-rights-probe.elf' not in original, 'would overwrite existing probe')
    compiler = sdk/'bin/x86_64-linux-musl-cc'
    src = root/'user/ported/socket_rights_probe.c'
    inputs = [src, root/'user/ported/cyxia_spawn.h', compiler, sdk/'build-report.json']
    inputs += [sdk/'sysroot/usr/lib'/n for n in ('libc.a','crt1.o','crti.o','crtn.o')]
    hashes = {str(p):sha(p) for p in inputs}
    catalog.mkdir(parents=True)
    for name in original:
        dest = catalog/name; dest.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(sdk/name, dest)
    elf = catalog/'socket-rights-probe.elf'
    argv = [str(compiler), '-O2', '-Wall', '-Wextra', '-Werror', str(src), '-o', str(elf)]
    print(json.dumps({'argv':argv,'inputs':hashes}), flush=True)
    with (catalog/'link.log').open('wb') as log:
        subprocess.run(argv, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=120)
    need({str(p):sha(p) for p in inputs} == hashes and os_x86.catalog_inputs(sdk) == original, 'SDK/source changed')
    need(os_x86.catalog_inputs(catalog) == {**original,'socket-rights-probe.elf':sha(elf)}, 'catalog mismatch')
    identity(root, TEST_TREE)
    (catalog/'origin.json').write_text(json.dumps({'inputs':hashes,'argv':argv,'original_catalog':original,'elf_sha256':sha(elf)},indent=2)+'\n')

def snap(raw):
    rows = raw.splitlines()
    starts = [i for i,s in enumerate(rows) if s.startswith(b'AI_SYSTEM ')]
    ends = [i for i,s in enumerate(rows) if s.startswith(b'AI_SYSTEM_END')]
    need(len(starts)==len(ends)==1 and starts[0]<ends[0] and rows[starts[0]].startswith(b'AI_SYSTEM schema=1 ') and rows[ends[0]]==b'AI_SYSTEM_END','snapshot framing')
    def fields(prefix):
        matches = [(i,s) for i,s in enumerate(rows) if s.startswith(prefix+b' ')]
        need(len(matches)==1 and starts[0]<matches[0][0]<ends[0],'snapshot row '+repr(prefix))
        out = {}
        for tok in matches[0][1][len(prefix)+1:].split(b' '):
            m = re.fullmatch(rb'([A-Za-z_][A-Za-z_0-9]*)=([0-9]+)',tok)
            need(m is not None and m[1].decode() not in out,'snapshot field'); out[m[1].decode()] = int(m[2])
        return out
    return {'objects':fields(b'OFD_OBJECTS'),'domains':{n:fields(b'AI_DOMAIN name='+n.encode()) for n in ('ancillary_messages','ancillary_references')}}

def audit(root, out):
    identity(root, TEST_TREE)
    g = out/'guest'; raw = (g/'serial.raw').read_bytes(); result = json.loads((g/'result.json').read_text())
    need(0<len(raw)<4*1024*1024 and sha(g/'serial.raw')==result['serial_sha256'],'raw UART identity')
    need((out/'guest.exit').read_text().strip()=='0' and result['status']=='PASS' and result['qemu_exit_code']==0 and result['serial_eof'] is True,'terminal receipts')
    need(result['program']=='socket-rights-probe' and result['checks']==CHECKS and result['full_os_verified'] is False,'probe identity')
    for name in FILES[:3]+['tools/os_socket_rights_probe.py']:
        need(result['producers'][name]==sha(root/name),'producer '+name)
    build=json.loads((out/'build/build-manifest.json').read_text())
    need(build['control_plane']=='off' and build['target']=='x86_64-unknown-none' and build['profile']=='release' and build['cpus']==4 and set(build['features'])=={'os-runtime','graphics','ported','full-os','v0302-candidate'},'build profile')
    need(result['image_sha256']==sha(out/'build/boot.bin')==build['artifacts']['boot.bin'],'image identity')
    need(sha(out/'build/kernel.elf')==build['artifacts']['kernel.elf'] and sha(out/'catalog/socket-rights-probe.elf')==build['external_inputs']['socket-rights-probe.elf'],'ELF identity')
    commands=json.loads((g/'commands.json').read_text())
    need([c['command'] for c in commands]==['ai system','posix exec socket-rights-probe','ai system'],'commands')
    a,b,c=[x['serial_offset'] for x in commands]; need(0<=a<b<c<len(raw),'command offsets')
    window=raw[b:c]; start=list(re.finditer(rb'^ELF pid=(\d+) started;',window,re.M)); need(len(start)==1,'parent start')
    exits=list(re.finditer(rb'^USER pid='+start[0][1]+rb' Exited code=0(?:\s|$)',window,re.M)); need(len(exits)==1 and start[0].end()<exits[0].start(),'parent exit')
    expected=[b'SOCKET_RIGHTS_PROBE START']+[('SOCKET_RIGHTS_PROBE '+s+' PASS').encode() for s in CHECKS]+[b'SOCKET_RIGHTS_PROBE PASS']
    def markers(data): return [s for s in data.splitlines() if s.startswith(b'SOCKET_RIGHTS_PROBE ')]
    need(markers(raw)==markers(window[start[0].end():exits[0].start()])==expected,'stage identity/order/window')
    need(not re.search(rb'_PROBE (?:RESULT )?FAIL(?:[\s:]|\Z)',raw),'failure marker')
    need(b'CYXIA_CONTROL_PLANE enabled=false attachment=absent' in raw[a:b],'OFF witness')
    before,after=snap(raw[a:b]),snap(raw[c:]); need(before==result['reclamation']['before'] and after==result['reclamation']['after'],'raw receipt equality')
    need(set(OBJECTS)<=after['objects'].keys() and before['objects']==after['objects'] and after['objects']['capacity']>0 and all(v==0 for k,v in after['objects'].items() if k!='capacity'),'OFD zero state')
    deltas={}
    for name,values in after['domains'].items():
        prior=before['domains'][name]; d={k:values[k]-prior[k] for k in ('granted','released','grant_units','release_units','cancelled')}
        need(d['granted']==d['released']>0 and d['grant_units']==d['release_units']>0 and d['cancelled']>=0,'resource conservation '+name); deltas[name]=d
    print(json.dumps({'proof':'limited diagnostic, not formal acceptance','checks':CHECKS,'tested_tree':TEST_TREE,'raw_sha256':sha(g/'serial.raw'),'resource_deltas':deltas},indent=2))

if __name__=='__main__':
    phase,root,*args=sys.argv[1:]; root=Path(root).resolve(strict=True)
    if phase=='prepare': prepare(root,Path(args[0]).resolve(strict=True))
    elif phase=='link': link(root,Path(args[0]).resolve(strict=True),Path(args[1]).resolve())
    elif phase=='audit': audit(root,Path(args[0]).resolve(strict=True))
    else: raise SystemExit('unknown phase')
