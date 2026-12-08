#!/usr/bin/env python3
"""Isolated HOST diagnostic: real Vm and exact Heap method bodies, mocked pool/PTE/grant/AI.
No hardware, no production patch. Invoke from the bound product checkout.
"""
import os, pathlib, subprocess, sys, hashlib, json
ROOT=pathlib.Path.cwd()
HEAD='f5be6f1036f5e84fec1766994f09cae052dec847'
TREE='eef0f5348c58661125833406f286b457bdbf5b7e'
PATH='kernel/src/desktop/memory/user_heap.rs'
BLOB='a4eb77548af2bddf5ce70959444f9c21ed7e7fc5'
def git(*args): return subprocess.check_output(['git',*args],text=True).strip()
assert git('rev-parse','HEAD')==HEAD
assert git('rev-parse','HEAD^{tree}')==TREE
assert not git('status','--porcelain','--untracked-files=no')
assert git('hash-object',PATH)==BLOB
assert git('hash-object','crates/posix/src/vm.rs')=='7e4536f36d441dddfb9033cc2360c7a19db6527e'
src=(ROOT/PATH).read_text()
def cut(a,b):
    assert src.count(a)==1 and src.count(b)==1
    start=src.index(a); end=src.index(b,start); return src[start:end]
unmap=cut('    fn unmap_slot_with_revoke(', '    pub fn clear(&mut self)')
stage=cut('    fn stage(&mut self, page: vm::Page)', '    fn unstage(&mut self, page: vm::Page)')
fixture=r'''
use cyxia_posix::{vm::{self, Vm, PageBatch}, Errno};
use std::cell::RefCell;
#[derive(Clone,Copy,Debug,PartialEq,Eq)] struct FrameHandle(u64);
impl FrameHandle { fn address(self)->Address { Address(self.0*4096) } }
struct Address(u64);
#[derive(Clone,Copy)] struct Owner {task:u32}
#[derive(Clone,Copy)] struct Allocation {start:u64,pages:usize,redemption:u64}
struct PageCount(u32);
struct ReleaseReceipt;
impl ReleaseReceipt {unsafe fn after_revoke(_:u64,_:Owner,n:PageCount)->Self {assert_eq!(n.0,3);Self}}
#[derive(Default)] struct Ledger {receipts:usize}
impl Ledger {fn release_completed(&mut self,_:ReleaseReceipt)->Result<(),()> {self.receipts+=1;Ok(())}}
struct Usage {allocations:usize,largest_free:u32}
struct Table;
impl Table {fn remove(&mut self,_:usize){} fn set(&mut self,_:usize,_:u64,_:u8)->Result<(),Errno>{Ok(())}}
enum Domain {Anonymous}
mod ai {use super::Domain; pub struct Counter; impl Counter{pub fn release(&mut self,_:u64){}} pub fn record(_:Domain,f:impl FnOnce(&mut Counter)){f(&mut Counter)}}
mod pool {
 use super::*;
 #[derive(Default)] pub struct State {pub held:Vec<FrameHandle>,pub next:u64,pub calls:usize,pub fail_at:Option<usize>,pub reject_precheck:bool}
 thread_local!{pub static S:RefCell<State>=RefCell::new(State::default());}
 pub fn reset(fail_at:Option<usize>,reject_precheck:bool){S.with(|s|*s.borrow_mut()=State{next:1,fail_at,reject_precheck,..State::default()})}
 pub fn allocate(_:u32)->Result<FrameHandle,Errno>{S.with(|s|{let mut s=s.borrow_mut();let h=FrameHandle(s.next);s.next+=1;s.held.push(h);Ok(h)})}
 pub fn check_owned(h:FrameHandle,_:u32)->Result<(),Errno>{S.with(|s|{let s=s.borrow();if !s.reject_precheck && s.held.contains(&h){Ok(())}else{Err(Errno::Io)}})}
 pub fn release(h:FrameHandle,_:u32)->Result<(),Errno>{S.with(|s|{let mut s=s.borrow_mut();s.calls+=1;if s.fail_at==Some(s.calls){return Err(Errno::Io)}let i=s.held.iter().position(|x|*x==h).ok_or(Errno::Io)?;s.held.remove(i);Ok(())})}
 pub fn held()->Vec<FrameHandle>{S.with(|s|s.borrow().held.clone())}
}
struct HeapBacking<'a>{tables:&'a mut [Table],frames:&'a mut [Option<FrameHandle>],owner:u32}
impl HeapBacking<'_>{
/* STAGE */
}
struct Heap {vm:Vm,batch:PageBatch,frames:Vec<Option<FrameHandle>>,tables:Vec<Table>,allocations:Vec<Option<Allocation>>,ledger:Ledger,owner:Option<Owner>,usage:Usage}
impl Heap {
 fn store_allocation(&mut self,slot:usize,a:Option<Allocation>){self.allocations[slot]=a;}
/* UNMAP */
 fn setup()->Self {
  let mut h=Self{vm:Vm::new(),batch:PageBatch::new(),frames:vec![None;vm::PAGE_COUNT],tables:(0..vm::PAGE_COUNT/512).map(|_|Table).collect(),allocations:vec![None],ledger:Ledger::default(),owner:Some(Owner{task:7}),usage:Usage{allocations:1,largest_free:0}};
  h.vm.allocate_into(3,&mut h.batch).unwrap();
  let mut b=HeapBacking{tables:&mut h.tables,frames:&mut h.frames,owner:7};
  for p in h.batch.iter(){b.stage(p).unwrap()}
  h.allocations[0]=Some(Allocation{start:h.batch.start(),pages:3,redemption:99});h
 }
 fn next_stage(&mut self){self.vm.allocate_into(3,&mut self.batch).unwrap();let mut b=HeapBacking{tables:&mut self.tables,frames:&mut self.frames,owner:7};for p in self.batch.iter(){b.stage(p).unwrap()}}
}
#[test] fn complete_control(){pool::reset(None,false);let mut h=Heap::setup();assert_eq!(h.unmap_slot_with_revoke(0,|_,_|{}),Ok(()));assert_eq!(h.vm.used(),0);assert_eq!(h.ledger.receipts,1);assert!(pool::held().is_empty());assert!(h.allocations[0].is_none());}
#[test] fn precheck_control(){pool::reset(None,true);let mut h=Heap::setup();let old=h.frames.clone();let result=h.unmap_slot_with_revoke(0,|_,_|panic!("unexpected revoke"));assert_eq!(result,Err(Errno::Io));assert_eq!(h.vm.used(),3);assert_eq!(h.frames,old);assert_eq!(h.ledger.receipts,0);}
#[test] fn partial_failure_then_new_allocation(){
 let mut missing=Vec::new();
 for fail in 1..=3 {
  pool::reset(Some(fail),false);let mut h=Heap::setup();let old=h.frames.iter().flatten().copied().collect::<Vec<_>>();let va=h.batch.start();
  assert_eq!(h.unmap_slot_with_revoke(0,|_,_|{}),Err(Errno::Io));assert!(h.allocations[0].is_some());assert_eq!(h.ledger.receipts,0);
  let used=h.vm.used();let retry=h.unmap_slot_with_revoke(0,|_,_|panic!("unexpected retry revoke"));
  let retained=old.iter().filter(|x|pool::held().contains(x)).copied().collect::<Vec<_>>();
  h.next_stage();let overwritten=retained.iter().filter(|x|!h.frames.contains(&Some(**x))).copied().collect::<Vec<_>>();
  println!("fail_at={fail} used_after_fail={used} retry={retry:?} old_va={va:#x} new_va={:#x} old_held={retained:?} old_handles_missing={overwritten:?}",h.batch.start());
  missing.extend(overwritten);
 }
 assert!(missing.is_empty(),"old held backing identities must remain reachable: {missing:?}");
}
'''.replace('/* STAGE */',stage).replace('/* UNMAP */',unmap)
# Fixture-only untracked file, no tracked modification or manifest edits. Refuse collision.
path=ROOT/'crates/posix/tests/r243_phys_slot_custody.rs'
assert path.parent.is_dir() and not path.exists()
with path.open('x') as f:f.write(fixture)
print(json.dumps({'head':HEAD,'tree':TREE,'source_blob':BLOB,'fixture_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'classification':'HOST_TEST: exact method bodies + real Vm; mocked pool/PTE/grant/AI; no product or hardware verdict'},sort_keys=True),flush=True)
cmd=['cargo','test','--locked','--offline','-p','cyxia-posix','--features','full-os','--target','x86_64-unknown-linux-gnu','--test','r243_phys_slot_custody','--','--nocapture','--test-threads=1']
print('ARGV='+json.dumps(cmd),flush=True)
try:
    rc=subprocess.run(cmd,env={**os.environ,'RUST_MIN_STACK':'8388608'},timeout=300).returncode
finally:
    path.unlink()
assert not git('status','--porcelain','--untracked-files=no')
sys.exit(rc)
