//! Independent host diagnostic derived from app_net_pending.rs (b15685d75870bc277f12af37273b9f8316da39cc).
//! Synthetic accepted-but-not-completed RESET witness; not actual DMA or a formal verdict.
#[allow(dead_code)]
#[path = "../../../kernel/src/arch/aarch64/production/net_app_backend.rs"]
mod backend;
use backend::{Backend, SLOTS};
use cyxia_kernel_core::security::network::profile::NetworkProfile;
use cyxia_net_transport::device::{self, MTU, Port};
use cyxia_net_transport::tcp_set::{
    AddressSource, Link, NetConfig, SLOT_BUFFER_SIZE, SlotState, SocketStorage, TcpSet,
};
use cyxia_posix::inet::InetBackend;
use std::{cell::RefCell, collections::VecDeque, rc::Rc};

#[derive(Default)]
struct Wire {
    inbox: [VecDeque<Vec<u8>>; 2],
    block_server_tx: bool,
    blocked_sends: usize,
    hold_reset: bool,
    accepted_resets: usize,
    pending_resets: usize,
    completion_queries: usize,
}

// Only the original server connection exists when the RESET is captured.
fn old_server_reset(f: &[u8]) -> bool {
    if f.len() < 54 || f[12..14] != [0x08, 0x00] || f[14] >> 4 != 4 || f[23] != 6
        || f[26..30] != [10, 0, 0, 1] || f[30..34] != [10, 0, 0, 2]
    {
        return false;
    }
    let ihl = usize::from(f[14] & 15) * 4;
    let tcp = 14 + ihl;
    ihl >= 20 && f.len() >= tcp + 20 && f[tcp..tcp + 2] == 9090u16.to_be_bytes()
        && f[tcp + 13] & 4 != 0
}

struct Endpoint(Rc<RefCell<Wire>>, usize);
impl Port for Endpoint {
    fn send(&mut self, frame: &[u8]) -> Result<(), device::Error> {
        let mut w = self.0.borrow_mut();
        if self.1 == 0 && w.block_server_tx {
            w.blocked_sends += 1;
            return Err(device::Error::WouldBlock);
        }
        if self.1 == 0 && old_server_reset(frame) {
            w.accepted_resets += 1;
            if w.hold_reset { w.pending_resets += 1; }
        }
        w.inbox[1 - self.1].push_back(frame.to_vec());
        Ok(())
    }
    fn receive(&mut self, bytes: &mut [u8; MTU]) -> Result<Option<usize>, device::Error> {
        Ok(self.0.borrow_mut().inbox[self.1].pop_front().map(|frame| {
            bytes[..frame.len()].copy_from_slice(&frame);
            frame.len()
        }))
    }
    fn tx_quiescent(&self) -> bool {
        let mut w = self.0.borrow_mut();
        if self.1 == 0 {
            w.completion_queries += 1;
            w.pending_resets == 0
        } else { true }
    }
}
fn stack<const N: usize>(wire: &Rc<RefCell<Wire>>, side: usize) -> TcpSet<'static, Endpoint, N> {
    let n = side as u8 + 1;
    let link = Link { mac: [2, 0, 0, 0, 0, n], random_seed: u64::from(n) };
    let config = NetConfig::checked([10, 0, 0, n], 24, [0; 4]).unwrap();
    let buffers = || vec![[0; SLOT_BUFFER_SIZE]; N].leak().try_into().unwrap();
    let storage = (0..=N).map(|_| SocketStorage::EMPTY).collect::<Vec<_>>().leak();
    TcpSet::new(Endpoint(Rc::clone(wire), side), link, AddressSource::Static(config),
        0, buffers(), buffers(), storage).unwrap()
}
fn run(hold: bool) {
    let wire = Rc::new(RefCell::new(Wire::default()));
    let mut s = stack::<SLOTS>(&wire, 0);
    let mut peer = stack::<3>(&wire, 1);
    let mut server = Backend::new(&mut s, NetworkProfile {
        pending_limit: 1, ..NetworkProfile::reference()
    });
    let mut now = 0;
    let pump = |server: &mut Backend<'_, '_, Endpoint>, peer: &mut TcpSet<'_, Endpoint, 3>, now: &mut u64| {
        for _ in 0..30 {
            *now += 10;
            peer.poll(*now).unwrap();
            server.poll(*now).unwrap();
        }
    };
    let target = [10, 0, 0, 1];
    let listener = server.listen(9090).unwrap();
    peer.connect(0, target, 9090).unwrap();
    pump(&mut server, &mut peer, &mut now);
    assert_eq!(server.set_ref().state(0), SlotState::Established, "fixture: original connection");
    wire.borrow_mut().block_server_tx = true;
    peer.send(0, b"pending").unwrap();
    pump(&mut server, &mut peer, &mut now);
    assert!(wire.borrow().blocked_sends > 0, "fixture: actual staging backpressure");
    now += 60_001;
    server.poll(now).unwrap();
    assert!(server.set_ref().close_pending(0), "fixture: outstanding protocol work");
    server.close(listener);
    assert_eq!(server.listen(9090), Err(cyxia_posix::Errno::Nobufs), "fixture: blocked reset control");
    {
        let mut w = wire.borrow_mut();
        w.hold_reset = hold;
        w.block_server_tx = false;
    }
    pump(&mut server, &mut peer, &mut now);
    let before = server.set_ref().state(0);
    let next = server.listen(9090);
    let after = server.set_ref().state(0);
    {
        let w = wire.borrow();
        assert!(w.accepted_resets > 0, "fixture: no actual reset was accepted; no product assertion");
        assert_eq!(w.pending_resets > 0, hold, "fixture: completion witness mismatch");
        println!("hold={hold} accepted_resets={} pending_resets={} queries={} before={before:?} admission={next:?} after={after:?}",
            w.accepted_resets, w.pending_resets, w.completion_queries);
    }
    if hold {
        // Diagnostic hypothesis: absent a proven custody transfer, the original slot
        // may not be freed or rearmed while its accepted RESET completion is UNKNOWN.
        // This does not require unrelated slots to stop admitting legal work.
        assert_ne!(before, SlotState::Free, "old slot marked Free before synthetic completion");
        assert_ne!(after, SlotState::Listening, "old slot rearmed before synthetic completion");
        let mut w = wire.borrow_mut();
        w.pending_resets = 0;
        w.hold_reset = false;
    } else {
        assert_eq!(before, SlotState::Free, "completed reset must allow reuse");
        assert!(next.is_ok(), "completed reset must allow a listener");
    }
    pump(&mut server, &mut peer, &mut now);
    let listener = match next { Ok(id) => id, Err(_) => server.listen(9090).unwrap() };
    peer.connect(1, target, 9090).unwrap();
    pump(&mut server, &mut peer, &mut now);
    let child = server.accept(listener).unwrap().unwrap();
    assert_eq!(server.send(child, b"ready"), Ok(5), "legal business recovery");
    pump(&mut server, &mut peer, &mut now);
    let mut received = [0u8; 5];
    assert_eq!(peer.recv(1, &mut received), Ok(5));
    assert_eq!(&received, b"ready");
}
#[test]
fn r246_completed_reset_allows_recovery() { run(false); }
#[test]
fn r246_accepted_reset_unknown_does_not_rearm_old_slot() { run(true); }
