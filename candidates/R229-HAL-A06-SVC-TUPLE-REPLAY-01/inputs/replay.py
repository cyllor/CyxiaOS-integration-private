#!/usr/bin/env python3
"""One immutable prior A06 ZIP; supplementary host checks only."""
import hashlib, json, struct, sys, zipfile
from pathlib import Path

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def expected(seed):
    return {0:seed,1:0x20000,2:5,10:1,11:31,12:0,30:0,31:0x10554,32:0x60000000,34:0x56000606}

def valid(c, seed):
    return all(c[i] == v for i, v in expected(seed).items())

p = Path(sys.argv[1])
require(p.stat().st_size == 1280587, 'ZIP length')
require(sha(p.read_bytes()) == 'bb4b40907b45b524615b7bf9ebf9aefc42b98f07f07783df5b3d14c3ad65eea4', 'exact artifact 16147727094')
with zipfile.ZipFile(p) as z:
    require(z.testzip() is None and len(z.namelist()) == len(set(z.namelist())), 'ZIP CRC/unique')
    read = lambda n: z.read('capture/'+n)
    for name, v in json.loads(read('inventory.json'))['files'].items():
        b = read(name)
        require(len(b) == v['bytes'] and sha(b) == v['sha256'], 'inventory '+name)
    require(sha(read('registers.elf')) == '4e44e81f9510229cb095b0c2a3e740cf7297de40c19a4c2cf75dba6d43868d07', 'exact fixture ELF')
    data = read('first.bin')
    require(data == read('last.bin') and read('config.bin') == read('config-observed.bin'), 'duplicate capture')
    w = struct.unpack('<5632Q', data)
    accepted = rejected = 0
    for j in range(6):
        b = 64+j*928
        seed = w[b+2]
        for k in range(4,8):
            i = b+32+k*112+8
            c = w[i:i+104]
            require(valid(c, seed), 'wrong SVC tuple')
            accepted += 1
            for field, value in expected(seed).items():
                mutation = list(c)
                mutation[field] = value ^ (1<<25 if field == 34 else 1)
                require(not valid(mutation, seed), 'wrong tuple accepted')
                rejected += 1
    require((accepted,rejected) == (24,240), 'control count')
    print(json.dumps({'scope':'HOST_SUPPLEMENTARY_ONLY','valid_svc':accepted,'rejected_mutations':rejected,'formal_verdict':False,'new_guest_runs':0,'artifact':16147727094,'raw_sha256':sha(data)},sort_keys=True))
