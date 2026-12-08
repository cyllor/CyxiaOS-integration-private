#!/usr/bin/env python3
"""Read-only follow-up to R231: one cold boot of identical failed-seed bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ARCHIVE = 'bcc42e24bcc5ca12c4808791bb0470e2de9129450aa8d92d648fadead6555964'
MEDIA = '07ada2fa58d2728a52e6da02607df23f71bee2cd81136f1029f16941dbc0b6e7'
HEAD = '943c29337be7d78a7760ff3a17453ac4988bd771'
TREE = '8cca3fbd714098187b797f539c7858ec807e60f1'
ARTIFACTS = {'kernel.elf': '3a298386b7bf37b8e85c07bf9ff7ff1cbfe9b4d7c2b24aa472962c5195689376',
             'boot.bin': 'd3c7a25e1296a70dd283f388e8e2c14165f39960ed72ee17d992c1b3001ea173'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect(archive):
    require(sha(archive.read_bytes()) == ARCHIVE, 'original artifact identity')
    with zipfile.ZipFile(archive) as z:
        require(len(z.infolist()) == len(set(z.namelist())) == 36, 'archive entries')
        require(z.testzip() is None, 'archive CRC')
        require(z.read('source.txt').decode().splitlines() == [HEAD, TREE], 'source identity')
        media = []
        for name in ('verify_cdcf_pci_recovery', 'verify_cdcf_media_cut'):
            raw = z.read(name + '/committed.raw')
            summary = json.loads(z.read(name + '/summary.json'))
            require(summary['status'] == 'FAIL' and int(z.read(name + '.exit')) == 1, 'original failure')
            require(summary['seed_image_observed'] == dict(status='OBSERVED', bytes=len(raw), sha256=MEDIA), 'observed media')
            require(len(raw) == 2097152 and sha(raw) == MEDIA, 'media identity')
            require(raw[:512] == raw[768*512:769*512] == bytes(512), 'both headers blank')
            require(b'cdcf-prior-committed' in raw[512:1024], 'orphan payload absent')
            media.append(raw)
        require(media[0] == media[1], 'not one deduplicated input')
        for name, digest in ARTIFACTS.items():
            require(sha(z.read('build/' + name)) == digest, 'original build image')
    return media[0]


def run(args, raw):
    import os_smoke
    import os_x86
    import x86_64 as pc
    from native_session import DEFAULT_NATIVE_LOCK, idle_native_host, native_lease
    from verify_cdcf_pci_recovery import guest, stats, require_pinned_qemu_version
    git = lambda *a: subprocess.check_output(['git', *a], text=True).strip()
    require(git('rev-parse', 'HEAD') == HEAD and git('rev-parse', 'HEAD^{tree}') == TREE, 'checkout')
    require(not git('status', '--porcelain', '--untracked-files=no'), 'tracked changes')
    build = args.build.resolve(strict=True)
    manifest = os_x86.validate_build(build)
    require(manifest['control_plane'] == 'off' and manifest['profile'] == 'release' and manifest['features'] == ['os-runtime', 'graphics'], 'build configuration')
    for name, digest in ARTIFACTS.items():
        require(sha((build / name).read_bytes()) == digest, 'build image changed')
    qemu = pc.executable(args.qemu)
    identity = pc.qemu_identity(qemu)
    require_pinned_qemu_version(identity['version'])
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    disk = out / 'replay.raw'
    disk.write_bytes(raw)
    result = dict(status='FAIL', source=[HEAD, TREE], input_sha256=MEDIA, archive_sha256=ARCHIVE,
                  qemu=identity, original_flush='UNKNOWN', formal_verdict=False, physical_power_loss_verified=False)
    try:
        with native_lease(DEFAULT_NATIVE_LOCK):
            idle_native_host()
            with guest(out / 'reboot', build, disk, qemu, exit_observation=result.setdefault('process_exit', {})) as (console, qmp):
                console.until(rb'STORAGE_EMPTY BOOTSTRAP; explicit checkpoint required')
                result['before'] = stats(qmp)
                # Console.command rejects every error: use the real UART path for this expected rejection.
                start = len(console.raw)
                console.commands.append(dict(command='cat /cdcf-state', serial_offset=start))
                console.sock.sendall(b'cat /cdcf-state\r')
                console.until(os_smoke.PROMPT, start)
                window = bytes(console.raw[start:])
                require(len(re.findall(rb'^error: NotFound\r?$', window, re.M)) == 1, 'missing exact absent-file rejection')
                require(b'cdcf-prior-committed' not in window, 'orphan payload exposed')
                result['after'] = stats(qmp)
                require(result['before'] == result['after'], 'read-only query issued block IO')
                require(result['after']['rd_operations'] == 2 and all(v == 0 for k,v in result['after'].items() if k != 'rd_operations'), 'unexpected device operations')
                require(not any(x in console.raw for x in (b'STORAGE_RECOVERED', b'STORAGE_DURABLE', b'STORAGE_CHECKPOINT_BEGIN')), 'unexpected durable effect')
            require(result['process_exit'] == dict(status='OBSERVED', returncode=0), 'guest cleanup exit')
        require(disk.read_bytes() == raw, 'cold boot changed media')
        require(sha(args.archive.read_bytes()) == ARCHIVE, 'original archive changed')
        result['status'] = 'PASS'
    except BaseException as error:
        result['error'] = f'{type(error).__name__}: {error}'
        raise
    finally:
        result['observed_copy_sha256'] = sha(disk.read_bytes())
        (out / 'summary.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--build', type=Path)
    parser.add_argument('--qemu')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    raw = inspect(args.archive)
    if any((args.build, args.qemu, args.output)):
        require(all((args.build, args.qemu, args.output)), 'all runtime arguments required')
        run(args, raw)
    else:
        print(json.dumps(dict(proof_class='AUXILIARY', media_sha256=sha(raw), bytes=len(raw), blank_headers=2, equivalent_inputs=2, guest='NOT_RUN'), sort_keys=True))
