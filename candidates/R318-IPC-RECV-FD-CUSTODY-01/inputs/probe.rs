use std::cell::{Cell, RefCell};
use cyxia_ai_fs::FileSystem;
use cyxia_posix::{Errno, OpenDescriptions, Process, Released, ancillary::Received, pipe::Pipes, unix::{Handle, UnixSockets}};
thread_local! {
    static SOCKETS: RefCell<UnixSockets> = RefCell::new(UnixSockets::new());
    static OBJECTS: OpenDescriptions = OpenDescriptions::new();
    static PIPES: RefCell<Pipes> = RefCell::new(Pipes::new());
    static MODE: Cell<u8> = const { Cell::new(0) };
    static RECEIPTS: Cell<usize> = const { Cell::new(0) };
}
mod unix {
    use super::*;
    pub fn with<T>(f: impl FnOnce(&mut UnixSockets) -> Result<T, Errno>) -> Result<T, Errno> { SOCKETS.with(|s| f(&mut s.borrow_mut())) }
    pub fn handle(raw: u64) -> Handle { Handle::from_raw(raw) }
    pub fn receipt_release(n: usize, cancelled: bool) { assert!(!cancelled); RECEIPTS.set(RECEIPTS.get()+n); }
}
mod objects {
    use super::*;
    pub fn release(fs: &mut FileSystem, item: Option<Released>) -> Result<(), Errno> {
        if item.is_none() { return Ok(()); }
        let batch = OBJECTS.with(|o| unix::with(|s| o.reclaim_socket_rights(fs,s,item,&[],false)))?;
        for item in batch.external.into_iter().flatten() {
            match item {
                Released::Pipe { owner, handle } => {
                    if MODE.get()==1 { return Err(Errno::Io); }
                    PIPES.with(|p| p.borrow_mut().close(owner,handle))?;
                    if MODE.get()==2 { return Err(Errno::Io); }
                },
                _=>panic!("unexpected external release"),
            }
        }
        Ok(())
    }
}
mod receiver {
    use super::*;
    pub struct Runner<'a,'b> { pub process: &'a mut Process<'b> }
    impl Runner<'_, '_> {
        pub fn recv(&mut self, fs:&mut FileSystem, owner:u32, handle:u64, bytes:&mut [u8], control_length:usize, flags:u64) -> (Result<usize,Errno>,Option<Received>) {
            const CMSG_CLOEXEC:u64=0x4000_0000;
            let capacity=bytes.len();
            let mut received=None;
            let result = // EXACT_RECV_INSERT
            ;
            (result,received)
        }
    }
}
fn case(mode:u8) {
    MODE.set(mode);
    OBJECTS.with(|objects| {
        let mut fs=FileSystem::new();
        let mut p=Process::empty(objects,1);
        let initial=unix::with(|s| Ok(s.capacity())).unwrap();
        let free=PIPES.with(|p|p.borrow().free());
        let [a,b]=unix::with(|s|s.socketpair(1)).unwrap();
        let tx=p.install_socket(a.raw(),0).unwrap();
        let rx=p.install_socket(b.raw(),0).unwrap();
        let event=p.eventfd(7,0).unwrap();
        let [reader,writer]=PIPES.with(|p|p.borrow_mut().pair(1)).unwrap();
        let [rfd,wfd]=p.install_pipe([reader,writer],0).unwrap();
        let ticket=p.stage_rights(&[event,rfd]).unwrap();
        assert_eq!(unix::with(|s|s.write_message(1,a,b"A",Some(ticket))),Ok(1));
        objects.commit_rights(ticket).unwrap();
        assert!(p.close(&mut fs,event).unwrap().is_none());
        assert!(p.close(&mut fs,rfd).unwrap().is_none());
        assert_eq!(unix::with(|s|s.write(1,a,b"B")),Ok(1));
        let before:Vec<i32>=(0..p.fd_limit() as i32).filter(|fd|p.flags(*fd).is_ok()).collect();
        let mut bytes=[0u8;1];
        let (result,received)=receiver::Runner{process:&mut p}.recv(&mut fs,1,b.raw(),&mut bytes,20,0x4000_0000);
        assert_eq!(bytes,*b"A");
        let added:Vec<i32>=(0..p.fd_limit() as i32).filter(|fd|p.flags(*fd).is_ok()&&!before.contains(fd)).collect();
        assert_eq!(added.len(),1);
        assert_eq!(p.is_eventfd(added[0]),Ok(true));
        assert_eq!(p.close_on_exec(added[0]),Ok(true));
        assert_eq!(objects.snapshot().inflight_messages,0);
        assert_eq!(objects.snapshot().inflight_references,0);
        if mode==0 {
            assert_eq!(result,Ok(1));
            let out=received.as_ref().unwrap();
            assert_eq!((out.count,out.original_count,out.truncated),(1,2,true));
            assert_eq!(out.fds[0],added[0]);
            assert_eq!(RECEIPTS.get(),2);
        } else {
            assert_eq!(result,Err(Errno::Io));
            assert!(received.is_none());
            assert_eq!(RECEIPTS.get(),0);
        }
        let next=unix::with(|s|s.read_message(1,b,&mut bytes)).unwrap();
        assert_eq!(next,(1,None)); assert_eq!(bytes,*b"B");
        let pipe=PIPES.with(|p|p.borrow_mut().write(1,writer,b"x"));
        assert_eq!(pipe,if mode==1 {Ok(1)} else {Err(Errno::Pipe)});
        println!("mode={mode} result={result:?} returned_fd={} installed_fd={} receipts={} pipe={pipe:?} conditional_only=true",received.is_some(),added[0],RECEIPTS.get());
        // Cleanup uses fixture-observed identity, not a production recovery path.
        MODE.set(0);
        if mode==1 { PIPES.with(|p|p.borrow_mut().close(1,reader)).unwrap(); }
        for fd in [added[0],wfd,tx,rx] {
            let released=p.close(&mut fs,fd).unwrap();
            objects::release(&mut fs,released).unwrap();
        }
        assert_eq!(objects.snapshot().live,0);
        assert_eq!(unix::with(|s|Ok(s.capacity())).unwrap(),initial);
        assert_eq!(PIPES.with(|p|p.borrow().free()),free);
    });
}
fn main(){ for mode in 0..=2 {std::thread::Builder::new().stack_size(16*1024*1024).spawn(move||case(mode)).unwrap().join().unwrap();} }
