import hashlib,json,re,struct,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tools'))
import os_smoke,os_x86
import verify_cdcf_pci_recovery as p
from storage import create_disk
from v13_fault_disk import Backend,Server
from native_session import DEFAULT_NATIVE_LOCK,idle_native_host,native_lease

def req(ok,msg):
    if not ok: raise ValueError(msg)

DURABLE=b'STORAGE_DURABLE generation=1 slot=0 bytes=164 flushes=2 MECHANISM'
RECOVERY=b'STORAGE_RECOVERY operation=Flush result=unknown dma_stop=Err(Timeout) backend=ModernPci'
ERROR=b'STORAGE_ERROR Timeout MECHANISM; disk retained; restart required'
READ_ONLY=b'STORAGE_READ_ONLY prior_checkpoint=absent'
def classify(raw, allow_unknown):
    lines=bytes(raw).split(b'\n')[:-1]
    lines=[l.rstrip(b'\r') for l in lines]
    fatal=(b'X86_FAIL',b'NATIVE_SERVICE_PANIC',b'NATIVE_SERVICE_CHECK_FAILED',b'POSIX CHECK FAILED',b' panicked at ',b'start failed:',b'pair failed:')
    req(not any(x in raw for x in fatal) and not re.search(rb'_PROBE (?:RESULT )?FAIL[\s:]',raw),'unexpected guest failure')
    durable=[i for i,l in enumerate(lines) if b'STORAGE_DURABLE' in l]
    recovery=[i for i,l in enumerate(lines) if b'STORAGE_RECOVERY' in l]
    errors=[i for i,l in enumerate(lines) if b'STORAGE_ERROR' in l]
    readonly=[i for i,l in enumerate(lines) if b'STORAGE_READ_ONLY' in l]
    req(len(durable)<=1 and len(recovery)<=1 and len(errors)<=1 and len(readonly)<=1,'duplicate terminal record')
    if durable:
        req(lines[durable[0]]==DURABLE and not (recovery or errors or readonly),'contradictory durable state')
        return 'DURABLE'
    if recovery or errors or readonly:
        req(allow_unknown,'unexpected failure in zero-delay control')
        req(bool(recovery),'missing recovery cause')
        line=lines[recovery[0]]
        if line==RECOVERY:
            req(not readonly,'stop failure cannot prove read-only rebind')
            if errors:
                req(lines[errors[0]]==ERROR and errors[0]>recovery[0],'unexpected storage error')
                return 'UNKNOWN_STOP_TIMEOUT'
        else:
            # Accept only an explicitly observed successful stop plus read-only rebind.
            req(re.fullmatch(rb'STORAGE_RECOVERY operation=Flush result=unknown dma_stop=Ok\(\(\)\) backend=ModernPci',line) is not None,'unrecognized recovery state')
            req(not errors,'unexpected storage error')
            if readonly:
                req(lines[readonly[0]]==READ_ONLY and readonly[0]>recovery[0],'invalid read-only terminal')
                return 'UNKNOWN_READ_ONLY'
    return None

def capture(console, deadline):
    # Diagnostic-only raw observation. Do not alter the shared normal-path guard.
    for _ in range(64):
        req(time.monotonic()<=deadline,'capture deadline exceeded')
        try: data=console.sock.recv(65536)
        except BlockingIOError: break
        req(bool(data),'serial EOF before observation complete')
        req(len(console.raw)+len(data)<4*1024*1024,'serial budget exceeded')
        console.raw.extend(data)
        with console.capture_path.open('ab') as f: f.write(data)
    else: raise ValueError('per-pump read budget exceeded')
    req(console.process.poll() is None,'QEMU exited during observation')

class DelayBackend(Backend):
    def __init__(self,*args,delay_ms,**kwargs):
        super().__init__(*args,**kwargs)
        self.delay_ms=delay_ms
        self.delays=[]
    def apply(self,request,body):
        data=super().apply(request,body)
        if self.armed and request['kind']==3 and not self.delays:
            row=dict(request_id=request['id'],handle=request['handle'],mutation=request['mutation'],after_persist_ns=time.monotonic_ns(),delay_ms=self.delay_ms)
            self.delays.append(row)
            time.sleep(self.delay_ms/1000)
            row['before_reply_ns']=time.monotonic_ns()
        return data

def run_case(case,delay_ms,out,build,qemu):
    d=out/case;d.mkdir()
    disk=create_disk(d/'disk.raw')
    inputs=dict(delay_ms=delay_ms,scope='first post-arm FLUSH after persistence before NBD reply',initial_sha256=p.pc.sha(disk),source='9feb227e84c753ea39db4c03a7281b69288837a9',tree='758bbc700fe913e6c49f2cdd93e72592c895022b',formal_verdict=False)
    f=d/'inputs.json';f.write_text(json.dumps(inputs,sort_keys=True)+'\n')
    b=DelayBackend(disk,d/'nbd',delay_ms=delay_ms,event_clock='host-monotonic-ns-v1',arm_input_sha256=p.pc.sha(f))
    record=dict(case=case,delay_ms=delay_ms,status='FAIL',formal_verdict=False,guest_clock_relation='UNKNOWN')
    console=None
    try:
        with tempfile.TemporaryDirectory(prefix='r276-nbd-') as temp:
            s=Server(b,Path(temp)/'b.sock')
            try:
                with p.guest(d/'guest',build,disk,qemu,nbd_socket=s.path) as (console,qmp):
                    console.until(rb'STORAGE_EMPTY BOOTSTRAP')
                    console.command('write /cdcf-state '+p.OLD)
                    b.arm()
                    start=len(console.raw)
                    console.commands.append(dict(command='storage checkpoint',serial_offset=start))
                    console.sock.sendall(b'storage checkpoint\r')
                    record['command_offset']=start
                    deadline=time.monotonic()+30
                    outcome=None
                    while time.monotonic()<deadline:
                        capture(console,deadline)
                        outcome=classify(console.raw[start:],delay_ms!=0)
                        if outcome: break
                        time.sleep(.005)
                    req(outcome is not None and time.monotonic()<=deadline,'terminal observation deadline')
                    req(b'STORAGE_REQUEST queued' in console.raw[start:],'checkpoint request not queued')
                    record['terminal_observed_ns']=time.monotonic_ns()
                    record['terminal']=outcome
                    end=time.monotonic()+1.5
                    # Keep the original observation duration; no additional Guest commands.
                    while time.monotonic()<end:
                        capture(console,end+.05)
                        req(classify(console.raw[start:],delay_ms!=0)==outcome,'terminal changed')
                        time.sleep(.005)
                    record['observation_end_ns']=time.monotonic_ns()
                    record['blockstats']=p.stats(qmp)
                    record['durable_seen']=b'STORAGE_DURABLE generation=1 ' in console.raw[start:]
                    record['unknown_seen']=outcome!='DURABLE'
            finally:
                s.close()
            req(s.error is None,'NBD server error: '+str(s.error))
        rows=[json.loads(x) for x in (d/'nbd'/'events.jsonl').read_text().splitlines()]
        req(len(b.delays)==1,'first FLUSH delay not executed exactly once')
        delay=b.delays[0];record['delay']=delay
        requests=[r for r in rows if r['event']=='request' and r.get('scope')=='armed']
        match=[r for r in requests if r['id']==delay['request_id']]
        ack=[r for r in rows if r['event']=='ack' and r['id']==delay['request_id']]
        req(len(match)==len(ack)==1 and match[0]['kind']==3 and match[0]['handle']==delay['handle'],'delayed FLUSH identity or ACK missing')
        req(delay['before_reply_ns']-delay['after_persist_ns']>=delay_ms*1000000,'delay not applied')
        req(ack[0]['monotonic_ns']>=delay['before_reply_ns'],'ACK preceded delay')
        record['first_flush_request']=match[0];record['first_flush_ack']=ack[0]
        record['armed_mutations']=[(r['id'],r['kind'],r['offset'],r['length']) for r in requests if r['kind'] in (1,3)]
        record['request_to_ack_ns']=ack[0]['monotonic_ns']-match[0]['monotonic_ns']
        raw=disk.read_bytes();record['disk_sha256']=hashlib.sha256(raw).hexdigest()
        if record['unknown_seen']:
            req(not record['durable_seen'] and raw[:512]==bytes(512),'unknown path published a durable header')
            req(not any(r['kind']==1 and r['offset']==0 for r in requests),'header WRITE after unknown')
            record['outcome']=record['terminal']+'_NO_HEADER'
            record['dma_retirement_proven']=False
            record['late_ack_guest_consumption']='UNKNOWN'
        else:
            req(record['durable_seen'],'no durable outcome')
            record['snapshot']=p.snapshot(disk,1,0)
            record['outcome']='DURABLE'
        req(delay_ms!=0 or record['outcome']=='DURABLE','zero-delay control did not establish checkpoint')
        if delay_ms!=0: req(record['unknown_seen'],'delayed negative control did not reach UNKNOWN')
        req(record['observation_end_ns']>=ack[0]['monotonic_ns'],'ACK not within observation window')
        req(console.process.returncode==0,'QEMU failed to exit normally')
        record['status']='DIAGNOSTIC_COMPLETE'
    except Exception as exc:
        record['error']=f'{type(exc).__name__}: {exc}'
    finally:
        record['qemu_returncode']=console.process.returncode if console else None
        record['delay_records']=b.delays
        record['evidence_sha256']={str(x.relative_to(d)):hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted(d.rglob('*')) if x.is_file()}
        (d/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    return record

if sys.argv[1:] == ['--self-test']:
    ok=[(DURABLE+b'\n',False,'DURABLE'),(RECOVERY+b'\n'+ERROR+b'\n',True,'UNKNOWN_STOP_TIMEOUT'),(RECOVERY+b'\n',True,None)]
    for raw,allow,expected in ok: req(classify(raw,allow)==expected,'self-test positive')
    bad=[(RECOVERY+b'\n'+ERROR+b'\n',False),(RECOVERY+b'\n'+ERROR+b'\n'+DURABLE+b'\n',True),(RECOVERY+b'\n'+READ_ONLY+b'\n',True),(ERROR+b'\n',True),(RECOVERY+b'\n'+ERROR+b'\n'+b'X86_FAIL\n',True)]
    for raw,allow in bad:
        try: classify(raw,allow)
        except ValueError: continue
        raise AssertionError('self-test false acceptance')
    print('observer self-test: 8/8')
    sys.exit(0)

out=Path(sys.argv[1]).resolve();qemu=p.pc.executable(sys.argv[2]);build=out/'build'
os_x86.validate_build(build);p.require_pinned_qemu_version(p.pc.qemu_identity(qemu)['version'])
results=[]
with native_lease(DEFAULT_NATIVE_LOCK):
    for case,delay in [('control_0ms',0),('delay_750ms',750)]:
        idle_native_host();results.append(run_case(case,delay,out,build,qemu))
(out/'results.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
sys.exit(0 if len(results)==2 and all(r['status']=='DIAGNOSTIC_COMPLETE' for r in results) else 1)
