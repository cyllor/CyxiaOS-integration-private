#!/usr/bin/env python3
"""R289 experiment, one execution only, stricter independent output oracle.
No production writes; original source artifact is immutable; two scratch disks.
This replaces the unsubmitted R289 draft, not a second experiment.
"""
import argparse,json,sys
from pathlib import Path
import cold_gate_probe as prior
import strict_oracle as oracle

original_observe=prior.observe_case

def checked_observe(out,build,qemu,initial):
    r=original_observe(out,build,qemu,initial)
    r['prior_oracle_outcome']=r['outcome']
    r['outcome']='UNKNOWN_STRICT_ORACLE'
    try:
        if 'error' in r:
            raise ValueError('original observation incomplete: '+r['error'])
        commands=json.loads((out/'guest'/'commands.json').read_text())
        expected=['cat /cdcf-state','write /r289-new '+prior.NEW.decode(),'cat /r289-new','storage checkpoint']
        oracle.require([c['command'] for c in commands]==expected,'unexpected command sequence')
        serial=(out/'guest'/'serial.raw').read_bytes()
        offsets=[c['serial_offset'] for c in commands]
        oracle.require(all(type(x) is int and 0<=x<len(serial) for x in offsets) and all(a<b for a,b in zip(offsets,offsets[1:])),'invalid command offsets')
        marker,length=oracle.terminal(serial[offsets[-1]:])
        r['strict_marker']=marker;r['strict_marker_bytes']=length
        r['outcome']=oracle.classify((out/'scratch.raw').read_bytes(),initial,marker,r['before_checkpoint'],r['after_checkpoint'],r['process_exit'],length)
    except (ValueError,OSError,KeyError,TypeError) as e:
        r['strict_error']=f'{type(e).__name__}: {e}'
    (out/'summary.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
    return r

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path);p.add_argument('--build',type=Path,required=True);p.add_argument('--qemu',required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();raw=prior.input_media(args.archive)
    prior.observe_case=checked_observe
    sys.exit(prior.runtime(args,raw))
