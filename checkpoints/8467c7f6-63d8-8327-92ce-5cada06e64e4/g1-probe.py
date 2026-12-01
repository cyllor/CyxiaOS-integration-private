"""Independent legacy export continuity diagnostic; never opens target writes."""
import hashlib, struct, json
from tests.host.test_v2_filesystem import SnapshotVolume, BLOCK, crc32c
from v020_g1_export_v2 import export_volume
from pathlib import Path

def run(case):
    t=SnapshotVolume(); t.setUp()
    try:
        t.checkpointed_history()
        if case in ('covered','crossing','later','gap-later'):
            begin={'covered':2,'crossing':4,'later':10,'gap-later':10}[case]
            at=40 if case=='gap-later' else 2
            t.transaction(at,begin,1,[(4102,t.read(4102))])
        elif case in ('unknown-version','unknown-kind','known-high','bad-crc-high'):
            h=t.record(1,5,struct.pack('<IIQ',1,0,BLOCK))
            struct.pack_into('<Q',h,32,3)
            if case=='unknown-version': struct.pack_into('<H',h,4,2)
            if case=='unknown-kind': struct.pack_into('<H',h,6,99)
            h[56:60]=bytes(4); struct.pack_into('<I',h,56,crc32c(h[:64]))
            if case=='bad-crc-high': h[56]^=1
            t.write(4097,h)
        elif case=='plain-payload-magic':
            h=bytearray(BLOCK); h[:4]=struct.pack('<I',0x43594c47);t.write(4097,h)
        else: raise AssertionError(case)
        before=t.path.stat(); out=t.path.with_name('export.zip')
        try:
            result=export_volume(t.path,out)
            outcome=result['status'];error=None
        except ValueError as e:
            outcome='REJECT';error=str(e)
        after=t.path.stat();assert before.st_mtime_ns==after.st_mtime_ns
        print(json.dumps(dict(case=case,outcome=outcome,error=error,archive=out.exists(),source_mtime_unchanged=True)),flush=True)
    finally: t.doCleanups()

if __name__=='__main__':
    for case in ('covered','crossing','later','gap-later','unknown-version','unknown-kind','known-high','bad-crc-high','plain-payload-magic'):
        run(case)
