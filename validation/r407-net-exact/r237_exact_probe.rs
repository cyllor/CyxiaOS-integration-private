// Host-only diagnostic, staged as an untracked test in a disposable checkout.
// Reuses the exact production tcp_contract fixture; no product code changes.
include!("tcp_contract.rs");

struct R237Port {
    inner: TestPort,
    settled: Rc<std::cell::Cell<bool>>,
}
impl Port for R237Port {
    fn send(&mut self, frame: &[u8]) -> Result<(), PortError> {
        self.inner.send(frame)
    }
    fn receive(&mut self, out: &mut [u8; MTU]) -> Result<Option<usize>, PortError> {
        self.inner.receive(out)
    }
    fn burst_capacity(&self) -> usize {
        self.inner.burst_capacity()
    }
    fn tx_quiescent(&self) -> bool {
        self.settled.get()
    }
}

#[test]
fn r237_relisten_without_rejection_cause() {
    use cyxia_net_transport::tcp::State;
    let link = Rc::new(RefCell::new(Link::default()));
    let settled = Rc::new(std::cell::Cell::new(true));
    let (mut rx, mut tx) = ([0; BUFFER_SIZE], [0; BUFFER_SIZE]);
    let mut storage = [Storage::EMPTY];
    let mut tcp = Tcp::new(R237Port { inner: TestPort { link, a: false }, settled },
        config(false), 0, &mut rx, &mut tx, &mut storage).unwrap();
    assert_eq!(tcp.state(), Ok(State::Closed));
    assert!(tcp.remote().is_none());
    assert!(tcp.terminal_tx_quiescent());
    let result = tcp.relisten_open_after_rejection();
    println!("R237 fresh Closed: result={result:?} state={:?}", tcp.state());
    assert_eq!(result, Ok(false), "no trusted rejection was recorded");
    assert_eq!(tcp.state(), Ok(State::Closed));
}

fn r237_exercise_rejected(mode: u8) {
    use cyxia_net_transport::tcp::State;
    let link = Rc::new(RefCell::new(Link::default()));
    let settled = Rc::new(std::cell::Cell::new(true));
    let (mut arx, mut atx, mut brx, mut btx) =
        ([0; BUFFER_SIZE], [0; BUFFER_SIZE], [0; BUFFER_SIZE], [0; BUFFER_SIZE]);
    let (mut sa, mut sb) = ([Storage::EMPTY], [Storage::EMPTY]);
    let mut a = Tcp::new(R237Port { inner: TestPort { link: link.clone(), a: true },
        settled: settled.clone() }, config(true), 0, &mut arx, &mut atx, &mut sa).unwrap();
    let mut b = Tcp::new(TestPort { link, a: false }, config(false), 0,
        &mut brx, &mut btx, &mut sb).unwrap();
    b.listen().unwrap();
    a.connect().unwrap();
    for ms in 0..40 { a.poll(ms).unwrap(); b.poll(ms).unwrap(); }
    assert_eq!(a.state(), Ok(State::Established));
    settled.set(false);
    a.abort_rejected().unwrap();
    for ms in 40..60 { a.poll(ms).unwrap(); b.poll(ms).unwrap(); }
    assert_eq!(a.state(), Ok(State::Closed));
    assert!(a.remote().is_none());
    assert!(!a.terminal_tx_quiescent());
    if mode == 0 {
        assert_eq!(a.relisten_open_after_rejection(), Ok(false));
        assert_eq!(a.state(), Ok(State::Closed));
        settled.set(true);
        a.poll(60).unwrap();
        assert!(a.terminal_tx_quiescent());
        assert_eq!(a.relisten_open_after_rejection(), Ok(true));
        assert_eq!(a.state(), Ok(State::Listen));
    } else {
        let result = if mode == 1 { a.connect() } else { a.listen() };
        println!("R237 UNKNOWN fixture: mode={mode} result={result:?} state={:?}", a.state());
        assert!(result.is_err(), "unsettled old TX must prevent direct reuse");
        assert_eq!(a.state(), Ok(State::Closed));
    }
}

#[test]
fn r237_rejected_relisten_positive_and_negative_control() { r237_exercise_rejected(0); }
#[test]
fn r237_unknown_direct_connect_refuses() { r237_exercise_rejected(1); }
#[test]
fn r237_unknown_direct_listen_refuses() { r237_exercise_rejected(2); }
