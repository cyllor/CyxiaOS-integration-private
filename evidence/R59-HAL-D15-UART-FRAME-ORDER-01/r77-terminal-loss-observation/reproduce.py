#!/usr/bin/env python3
"""Replay R77 using exact source, synthetic device callback; no native claim."""
import re, sys, subprocess, pathlib, hashlib
S,R,E=map(lambda s:pathlib.Path(s).resolve(),sys.argv[1:4]);E.mkdir(parents=True,exist_ok=True)
def run(args,log):
    r=subprocess.run(list(map(str,args)),cwd=E,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (E/log).write_bytes(r.stdout);r.check_returncode()
def extract(p,signature):
    m=re.findall(r'^'+signature+r'.*?^}',(S/p).read_text(),re.M|re.S)
    assert len(m)==1;return m[0]
c='kernel/src/arch/aarch64/console.rs'
(E/'console-under-test.rs').write_bytes((S/'crates/kernel-core/src/console.rs').read_bytes())
(E/'extracted.rs').write_text('\n'.join(extract(c,x) for x in [r'pub\(crate\) fn log\(',r'pub\(crate\) fn try_log\('])+'\n')
(E/'probe.rs').write_text(r'''extern crate self as cyxia_kernel_core;
use cyxia_contracts::{ConsoleOps, PlatformError, PhysAddr, UartResource};
use std::sync::atomic::{AtomicU64,Ordering};
#[path="console-under-test.rs"] pub mod console;
static UART:AtomicU64=AtomicU64::new(0x0900_0000);
static LOG_SEQUENCE:AtomicU64=AtomicU64::new(1);
static LOG_LOSS:AtomicU64=AtomicU64::new(0);
fn halt()->!{panic!("unexpected halt")}
mod interrupts {use super::*;pub struct Progress{pub bytes:AtomicU64}pub static TEST_PROGRESS:Progress=Progress{bytes:AtomicU64::new(0)};}
mod cyxia_driver_pl011 {use super::*;
thread_local!{static BYTES:std::cell::RefCell<Vec<u8>>=const{std::cell::RefCell::new(Vec::new())};static LIMIT:std::cell::Cell<Option<usize>>=const{std::cell::Cell::new(None)};}
pub struct Pl011;
impl Pl011{pub unsafe fn attach(_:UartResource)->Result<Self,PlatformError>{Ok(Self)}}
impl ConsoleOps for Pl011{fn try_write(&mut self,d:&[u8])->Result<usize,PlatformError>{assert!(d.len()<=64);let n=LIMIT.with(|r|match r.get(){None=>d.len(),Some(left)=>{let n=left.min(d.len());r.set(Some(left-n));n}});BYTES.with(|w|w.borrow_mut().extend_from_slice(&d[..n]));if n==0&&!d.is_empty(){Err(PlatformError::Again)}else{Ok(n)}}}
pub fn limit(n:Option<usize>){LIMIT.with(|r|r.set(n))}pub fn reset(){limit(None);BYTES.with(|w|w.borrow_mut().clear())}pub fn bytes()->Vec<u8>{BYTES.with(|w|w.borrow().clone())}}
include!("extracted.rs");
#[test]fn terminal_loss_and_next_frame_capture(){let mut records=String::new();for p in 0..=124{cyxia_driver_pl011::reset();LOG_SEQUENCE.store(1,Ordering::Relaxed);LOG_LOSS.store(0,Ordering::Relaxed);interrupts::TEST_PROGRESS.bytes.store(0,Ordering::Relaxed);cyxia_driver_pl011::limit(Some(p));log(&[b'A';96]);let a=cyxia_driver_pl011::bytes();let loss=LOG_LOSS.load(Ordering::Relaxed);assert_eq!(a.len(),p);assert_eq!(loss,u64::from(p<124));assert_eq!(LOG_SEQUENCE.load(Ordering::Relaxed),2);cyxia_driver_pl011::limit(None);log(b"B");let b=cyxia_driver_pl011::bytes();assert_eq!(b.len(),p+29);assert_eq!(LOG_SEQUENCE.load(Ordering::Relaxed),3);assert_eq!(LOG_LOSS.load(Ordering::Relaxed),loss);log(&[b'C';96]);let c=cyxia_driver_pl011::bytes();assert_eq!(c.len(),p+29+124);let hex=|b:&[u8]|b.iter().map(|x|format!("{x:02x}")).collect::<String>();records.push_str(&format!("{p}\t{loss}\t{}\t{}\t{}\n",hex(&a),hex(&b),hex(&c)));}std::fs::write("terminal-streams.tsv",records).unwrap();println!("125 prefix scenarios; 124 true dropped ordinary frames and one intact frame; subsequent short and long valid frame; no hardware execution");}
''')
run([R,'--edition=2024','--crate-name','cyxia_contracts','--crate-type','rlib',S/'crates/contracts/src/lib.rs','-o','libcyxia_contracts.rlib'],'contracts-build.log')
run([R,'--edition=2024','--test','probe.rs','--extern','cyxia_contracts=libcyxia_contracts.rlib','-o','probe'],'probe-build.log')
run([E/'probe','--nocapture','--test-threads=1'],'probe.log')
assert hashlib.sha256((E/'terminal-streams.tsv').read_bytes()).hexdigest()=='3a9d6150a4ba7a8d26dceac2803886feb42bd9b45915a9bbee175d1ed9d3dce6'
run([sys.executable,'-B',pathlib.Path(__file__).with_name('decode_probe.py'),S],'decoder.log')
assert hashlib.sha256((E/'decoder-observations.json').read_bytes()).hexdigest()=='2964875541264b0fab4d32d10f547600f2c066d9c362060138043136feae1a7f'
print('exact raw TSV and JSON reproduction: PASS')
