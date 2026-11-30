#!/usr/bin/env python3
"""Replay the immutable R43 archive in a separate layout, without modifying its bytes."""
import hashlib, json, pathlib, shutil, subprocess, sys, tempfile, zipfile
P=pathlib.Path
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
archive, source = map(lambda p:P(p).resolve(),sys.argv[1:])
assert sha(archive)=='87afca15b1858e37c9da8e4538f7f7ed602b09052087c59a4d687d66e3b95d68'
cases=('control','root-parent-dangling','gic-phandle-mismatch','gic-cells-2','duplicate-spi','spi-988-negative','timer-not-ppi-negative')
with tempfile.TemporaryDirectory(prefix='hal-r43-replay-') as td:
    root=P(td)/'original'; root.mkdir()
    with zipfile.ZipFile(archive) as z:
        names=z.namelist(); assert len(names)==len(set(names))==298
        assert all(not P(n).is_absolute() and '..' not in P(n).parts for n in names)
        z.extractall(root)
    m=json.loads((root/'deliver/handoff.json').read_text())
    entries=m['file_manifest']; assert len(entries)==297
    assert {e['path'] for e in entries}|{'deliver/handoff.json'}==set(names)
    for e in entries:
        p=root/e['path']; assert p.stat().st_size==e['bytes'] and sha(p)==e['sha256'], e['path']
    assert m['base_sha']=='908c6d1b230e73c0da524da33626bc5096503e17'
    assert m['base_tree']=='3144fe11df25f77cf10e3613df18ec4e1a87bd2c'
    # Source must have been independently reconstructed and indexed, without changes.
    tree=subprocess.check_output(['git','-C',str(source),'write-tree'],text=True).strip()
    assert tree==m['base_tree'],tree
    # Ensure tracked worktree matches index, not only the cached tree.
    subprocess.run(['git','-C',str(source),'diff','--exit-code','--quiet'],check=True)
    assert sha(root/'arm/baseline-1g.elf')=='2f472886b1f8d0d803b57363ae3b80b202015ce3e6609d081d17d8e62ffeda70'
    assert sha(root/'arm/candidate-1g.elf')=='ac427b90253f7190ba965501a0d8a336c678e8e16be04cf31c8e914ec1898f48'
    view=P(td)/'view'; (view/'ev').mkdir(parents=True); (view/'arm').mkdir()
    shutil.copyfile(root/'ev/recheck_1g.py',view/'ev/recheck_1g.py')
    (view/'arm/baseline-1g.elf').symlink_to(root/'arm/baseline-1g.elf')
    (view/'arm/smp-1g.elf').symlink_to(root/'arm/candidate-1g.elf')
    (view/'native-baseline').symlink_to(root/'native-baseline',target_is_directory=True)
    (view/'native-patched').symlink_to(root/'native-patched',target_is_directory=True)
    (view/'native-stock').mkdir()
    for i,c in enumerate(cases):
        origin='native-candidate' if i<5 else 'native-candidate-resume'
        (view/'native-stock'/c).symlink_to(root/origin/c,target_is_directory=True)
    # Never count the truncated first attempt for SPI-988 as a complete run.
    assert not (root/'native-candidate/spi-988-negative/summary.json').exists()
    subprocess.run([sys.executable,'-B',str(view/'ev/recheck_1g.py'),str(source)],check=True)
    original=json.loads((root/'ev/recheck-1g.json').read_text())
    replayed=json.loads((view/'ev/recheck-1g.json').read_text())
    assert original==replayed,'recorded result mismatch'
    print(json.dumps({'archive_files_verified':297,'source_tree':tree,'replay_result_matches_original':True,'stock_first_complete':5,'stock_resumed_complete':2,'original_archive_sha256':sha(archive)},sort_keys=True))
