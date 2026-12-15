// Diagnostic only: real Tcp/Ethernet/listener_frame, synthetic Port and budget.
// No claim about native Resident, real DMA, TLS authentication or G1.
include!("tcp_contract.rs");
use cyxia_net_transport::{ingress::{listener_frame, ListenerFrame}, tcp::State};

fn classify(f: &[u8]) -> Option<ListenerFrame> {
    let c = config(false);
    listener_frame(f, c.mac, c.local, c.peer, c.local_port)
}
struct GatePort {
    inner: TestPort,
    available: bool,
    listening: bool,
    allow: bool,
    blocked: bool,
    settled: bool,
    blocked_sends: usize,
    reads: usize,
    openings: usize,
    denials: usize,
    nonlistening_syn: usize,
}
impl Port for GatePort {
    fn send(&mut self, frame: &[u8]) -> Result<(), PortError> {
        if self.blocked {
            self.blocked_sends += 1;
            return Err(PortError::WouldBlock);
        }
        self.inner.send(frame)
    }
    fn receive(&mut self, out: &mut [u8; MTU]) -> Result<Option<usize>, PortError> {
        if !self.available { return Ok(None); }
        self.available = false;
        let Some(n) = self.inner.receive(out)? else { return Ok(None); };
        self.reads += 1;
        let kind = classify(&out[..n]);
        if self.listening {
            match kind {
                Some(ListenerFrame::Syn) if self.allow => self.openings += 1,
                Some(ListenerFrame::Syn) => { self.denials += 1; return Ok(None); }
                Some(ListenerFrame::Other) => (),
                None => return Ok(None),
            }
        } else if kind == Some(ListenerFrame::Syn) {
            self.nonlistening_syn += 1;
        }
        Ok(Some(n))
    }
    fn tx_quiescent(&self) -> bool { self.settled }
}
fn step(s: &mut Tcp<'_, GatePort>, ms: u64, listening: bool) {
    s.port_mut().available = true;
    s.port_mut().listening = listening;
    s.poll_ingress_phase(ms, &mut || {}).unwrap();
    if s.peer_ipv4().is_none() && let Some(remote) = s.remote() {
        let endpoint = std::net::SocketAddr::from(remote);
        assert_eq!(endpoint, "10.0.0.1:40001".parse::<std::net::SocketAddr>().unwrap(), "R289_SETUP_NOT_REACHED: peer");
        s.select_peer([10, 0, 0, 1], 40001);
    }
    s.poll_egress_phase(ms, &mut || {}).unwrap();
}
fn exercise(staged: bool, allow: bool) {
    let link = Rc::new(RefCell::new(Link::default()));
    let (mut ar, mut at, mut br, mut bt) = ([0; BUFFER_SIZE], [0; BUFFER_SIZE], [0; BUFFER_SIZE], [0; BUFFER_SIZE]);
    let (mut sa, mut sb) = ([Storage::EMPTY], [Storage::EMPTY]);
    let mut client = Tcp::new(TestPort { link: link.clone(), a: true }, config(true), 0, &mut ar, &mut at, &mut sa).unwrap();
    let mut cfg = config(false);
    cfg.peer = [0; 4]; cfg.peer_port = 0;
    let mut server = Tcp::new_with_open_peer(GatePort {
        inner: TestPort { link: link.clone(), a: false }, available: true,
        listening: true, allow: true, blocked: false, settled: true,
        blocked_sends: 0, reads: 0, openings: 0, denials: 0, nonlistening_syn: 0,
    }, cfg, 0, &mut br, &mut bt, &mut sb).unwrap();
    server.listen().unwrap(); client.connect().unwrap();
    let (mut arp, mut syn) = (None, None);
    for ms in 0..40 {
        client.poll(ms).unwrap();
        for f in &link.borrow().b {
            if classify(f) == Some(ListenerFrame::Syn) && syn.is_none() { syn = Some(f.clone()); }
            if f[12..14] == [8, 6] && classify(f) == Some(ListenerFrame::Other) && arp.is_none() { arp = Some(f.clone()); }
        }
        let listening = server.state() == Ok(State::Listen);
        step(&mut server, ms, listening);
    }
    assert_eq!(server.state(), Ok(State::Established), "R289_SETUP_NOT_REACHED: handshake");
    assert!(server.port().openings > 0, "R289_SETUP_NOT_REACHED: opening gate");
    let syn = syn.expect("R289_SETUP_NOT_REACHED: captured SYN");
    let arp = arp.expect("R289_SETUP_NOT_REACHED: captured ARP");
    // Controlled in-memory link: old peer stops; only listed frames injected.
    { let mut l = link.borrow_mut(); l.a.clear(); l.b.clear(); }
    server.abort_rejected().unwrap();
    server.port_mut().settled = false;
    server.port_mut().blocked = staged;
    step(&mut server, 40, false);
    assert!(!server.relisten_open_after_rejection().unwrap(), "R289_SETUP_NOT_REACHED: unsettled control");
    if staged {
        assert!(server.port().blocked_sends > 0, "R289_SETUP_NOT_REACHED: staged TX");
        let reads = server.port().reads;
        link.borrow_mut().b.push_back(arp);
        step(&mut server, 41, false);
        assert_eq!(server.port().reads, reads + 1, "R289_SETUP_NOT_REACHED: A staged");
        let n = server.port().nonlistening_syn;
        link.borrow_mut().b.push_back(syn.clone());
        server.port_mut().blocked = false;
        step(&mut server, 42, false);
        assert_eq!(server.port().nonlistening_syn, n + 1, "R289_SETUP_NOT_REACHED: B staged before relisten");
        assert!(link.borrow().b.is_empty(), "R289_SETUP_NOT_REACHED: B still on wire");
    } else {
        step(&mut server, 41, false);
        step(&mut server, 42, false);
    }
    assert_eq!(server.state(), Ok(State::Closed), "R289_SETUP_NOT_REACHED: Closed");
    assert!(server.remote().is_none(), "R289_SETUP_NOT_REACHED: endpoint retained");
    server.port_mut().settled = true;
    assert!(server.terminal_tx_quiescent(), "R289_SETUP_NOT_REACHED: synthetic settle");
    assert!(server.relisten_open_after_rejection().unwrap(), "R289_SETUP_NOT_REACHED: relisten");
    assert_eq!(server.state(), Ok(State::Listen));
    let (openings, denials) = (server.port().openings, server.port().denials);
    server.port_mut().allow = allow;
    link.borrow_mut().a.clear();
    if !staged { link.borrow_mut().b.push_back(syn); }
    step(&mut server, 43, true);
    println!("R289 reached: staged={staged} allow={allow} state={:?} opening_delta={} denial_delta={}", server.state(), server.port().openings-openings, server.port().denials-denials);
    if allow {
        assert_eq!(server.port().openings, openings + 1);
        assert_eq!(server.state(), Ok(State::SynReceived));
    } else {
        if !staged { assert_eq!(server.port().denials, denials + 1); }
        assert_eq!(server.port().openings, openings);
        assert_eq!(server.state(), Ok(State::Listen), "R289_ASSERTION: opening without current gate allowance");
    }
}
#[test] fn r289_staged_syn_must_not_bypass_new_listener_gate() { exercise(true, false); }
#[test] fn r289_fresh_syn_denied_control() { exercise(false, false); }
#[test] fn r289_fresh_syn_allowed_control() { exercise(false, true); }
