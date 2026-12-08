import importlib
import sys
from pathlib import Path
sys.path.insert(0, 'tools')
import verify_cdcf_pci_recovery as p
name, build, output, qemu = sys.argv[1:]
assert name in ('verify_cdcf_pci_recovery', 'verify_cdcf_media_cut')
m = importlib.import_module(name)
original = p.guest

def seed_fault(directory, *args, **kwargs):
    if directory.name != 'seed':
        raise RuntimeError('UNEXPECTED_SEED_PROGRESS: non-seed launch denied')
    kwargs['fault'] = True
    return original(directory, *args, **kwargs)

m.guest = seed_fault
m.run(Path(build), Path(output), qemu)
raise SystemExit(2)  # Unexpected return; expected-negative must raise in seed.
