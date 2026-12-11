use std::cell::{Cell, RefCell};
use cyxia_ai_fs::FileSystem;
use cyxia_posix::{Errno, OpenDescriptions, Process, Released, ancillary::Ticket, pipe::Pipes, unix::{Handle, UnixSockets}};
thread_local! {
    static SOCKETS: RefCell<UnixSockets> = RefCell::new(UnixSockets::new());
    static OBJECTS: OpenDescriptions = OpenDescriptions::new();
    static PIPES: RefCell<Pipes> = RefCell::new(Pipes::new());
    static MODE: Cell<u8> = const { Cell::new(0) };
}
fn with<T>(f: impl FnOnce(&mut UnixSockets) -> Result<T, Errno>) -> Result<T, Errno> {
    SOCKETS.with(|s| f(&mut s.borrow_mut()))
}
fn handle(raw: u64) -> Handle { Handle::from_raw(raw) }
fn discard(fs: &mut FileSystem, ticket: Ticket, cancelled: bool) -> Result<(), Errno> {
    let batch = OBJECTS.with(|o| with(|s| o.reclaim_socket_rights(fs, s, None, &[Some(ticket)], cancelled)))?;
    assert_eq!((batch.messages, batch.references), (1, 1));
    assert_eq!(batch.receipts.iter().flatten().count(), 1);
    assert_eq!(batch.external.iter().flatten().count(), 1);
    for item in batch.external.into_iter().flatten() {
        match item {
            Released::Pipe { owner, handle } => {
                if MODE.get() == 1 { return Err(Errno::Io); }
                PIPES.with(|p| p.borrow_mut().close(owner, handle))?;
                if MODE.get() == 2 { return Err(Errno::Io); }
            }
            _ => panic!("unexpected backend"),
        }
    }
    Ok(())
}
// EXACT_READ_INSERT
fn case(mode: u8) {
    MODE.set(mode);
    OBJECTS.with(|objects| {
        let mut fs = FileSystem::new();
        let mut p = Process::empty(objects, 1);
        let initial = with(|s| Ok(s.capacity())).unwrap();
        let free = PIPES.with(|p| p.borrow().free());
        let [a,b] = with(|s| s.socketpair(1)).unwrap();
        let tx = p.install_socket(a.raw(), 0).unwrap();
        let rx = p.install_socket(b.raw(), 0).unwrap();
        let [reader,writer] = PIPES.with(|p| p.borrow_mut().pair(1)).unwrap();
        let [rfd,wfd] = p.install_pipe([reader,writer], 0).unwrap();
        let ticket = p.stage_rights(&[rfd]).unwrap();
        assert_eq!(with(|s| s.write_message(1,a,b"A",Some(ticket))), Ok(1));
        objects.commit_rights(ticket).unwrap();
        assert!(p.close(&mut fs,rfd).unwrap().is_none());
        assert_eq!(with(|s| s.write(1,a,b"B")), Ok(1));
        let mut scratch = [0u8;1];
        let first = read(&mut fs,1,b.raw(),&mut scratch);
        assert_eq!(scratch, *b"A");
        let mut visible = Vec::new();
        // Mirrors the Linux caller's copyout gate, not actual guest copyout.
        if let Ok(n) = first { visible.extend_from_slice(&scratch[..n]); }
        assert_eq!(first, if mode == 0 { Ok(1) } else { Err(Errno::Io) });
        assert_eq!(objects.snapshot().inflight_messages,0);
        assert_eq!(objects.snapshot().inflight_references,0);
        assert_eq!(read(&mut fs,1,b.raw(),&mut scratch),Ok(1));
        assert_eq!(scratch,*b"B");
        visible.extend_from_slice(&scratch);
        assert_eq!(visible.as_slice(), if mode==0 { &b"AB"[..] } else { &b"B"[..] });
        assert_eq!(read(&mut fs,1,b.raw(),&mut scratch),Err(Errno::Again));
        let pipe_result = PIPES.with(|p| p.borrow_mut().write(1,writer,b"x"));
        if mode==1 {
            assert_eq!(pipe_result,Ok(1));
            PIPES.with(|p| p.borrow_mut().close(1,reader)).unwrap(); // fixture-only cleanup
        } else { assert_eq!(pipe_result,Err(Errno::Pipe)); }
        for fd in [wfd,tx,rx] {
            let released = p.close(&mut fs,fd).unwrap();
            let batch=with(|s| objects.reclaim_socket_rights(&mut fs,s,released,&[],false)).unwrap();
            for item in batch.external.into_iter().flatten() {
                match item { Released::Pipe{owner,handle}=>PIPES.with(|p| p.borrow_mut().close(owner,handle)).unwrap(), _=>panic!("unexpected cleanup") }
            }
        }
        assert_eq!(objects.snapshot().live,0);
        assert_eq!(with(|s| Ok(s.capacity())).unwrap(),initial);
        assert_eq!(PIPES.with(|p| p.borrow().free()),free);
        println!("mode={mode} first={first:?} visible={:?} pipe={pipe_result:?} conditional_only=true",visible);
    });
}
fn main() {
    for mode in 0..=2 {
        std::thread::Builder::new().stack_size(16*1024*1024).spawn(move || case(mode)).unwrap().join().unwrap();
    }
}
