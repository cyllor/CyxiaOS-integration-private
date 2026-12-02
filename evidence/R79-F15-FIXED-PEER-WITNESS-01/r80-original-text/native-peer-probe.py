"""Independent test peer; actual guest ELF and QEMU remain unchanged."""
import json,hashlib,socket,time,sys,threading
from pathlib import Path
import verify_v020_production as v
from v020_production_qemu import HostPeer,PEER_SAMPLE,PEER_WAIT_SECONDS
root=Path('/mnt/data/r79'); mode,name=sys.argv[1:3]; records=[]
# In the delayed-publication case the sample is actually sent, but its
# host witness is intentionally unavailable until QMP STOP returns.
stop_returned=threading.Event(); orig_execute=v.Qmp.execute
if mode=='late':
    def execute(self,command,*args,**kwargs):
        value=orig_execute(self,command,*args,**kwargs)
        if command=='stop':
            records.append({'event':'stop_response','ns':time.monotonic_ns()})
            stop_returned.set()
            # Ensure this injected observation race occurs before old validation.
            assert publication.wait(2), 'injected publication missing'
        return value
    publication=threading.Event(); v.Qmp.execute=execute
class TestPeer(HostPeer):
    def run(self):
        while not self.listening.wait(0.05):
            if self.stopping.is_set():
                self.result['error']='guest never listened'; return
        try:
            with socket.create_connection(('127.0.0.1',self.port),timeout=PEER_WAIT_SECONDS) as conn:
                sample=PEER_SAMPLE[:int(mode)] if mode.isdigit() else PEER_SAMPLE
                conn.sendall(sample); records.append({'event':'sendall_return','ns':time.monotonic_ns(),'length':len(sample),'sha256':hashlib.sha256(sample).hexdigest()})
                if mode=='late' and not stop_returned.wait(10):
                    raise ValueError('no stop response')
                self.result['sent']=len(sample); records.append({'event':'sent_publication','ns':time.monotonic_ns(),'length':len(sample)})
                if mode=='late': publication.set()
                self.result['closed_by_guest']=self.drain(conn)
        except (OSError,EOFError,ValueError,RuntimeError) as e:
            self.result['error']=type(e).__name__+': '+str(e)
if mode!='stock-peer': v.HostPeer=TestPeer
out=root/name
report=v.run(root/'arm/diagnostic.elf',out,timeout=35,qmp_stdio=True,expected_qemu_sha256='b062b91fdd81c0d4029b0fbbaa8566eb09881fd1f9a9dd1fb7258e7dce31c406')
result={'mode':mode,'events':records,'host_peer':report.get('host_peer'),'status':report['status'],'error':report.get('error'),'qemu_exit':report.get('qemu_exit'),'transport':report.get('transport'),'relay':report.get('observations',{}).get('echo_bytes_relayed')}
(root/'ev'/f'{name}-result.json').write_text(json.dumps(result,indent=2)+'\n'); print(json.dumps(result,indent=2));sys.exit(report['status']!='PASS')
