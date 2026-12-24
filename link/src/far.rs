//! Asking the other computer.

use crate::{Answer, NAME, NOT_LET_IN, Question, Wrong, hear, say, without_dot};
use iroh::endpoint::{Connection, ConnectionError, RecvStream, SendStream};
use iroh::{Endpoint, EndpointAddr, EndpointId, RelayUrl};
use n0_future::time::{Duration, Instant, timeout};
use std::collections::HashMap;
use std::sync::{Arc, Mutex};

const REACH: Duration = Duration::from_secs(8);
/// After this long without a word, a connection is tried out before it is used. The computer may have slept.
const QUIET: Duration = Duration::from_secs(8);
const PING: Duration = Duration::from_secs(3);

struct Way {
    connection: Connection,
    used: Instant,
}

/// The connections that are open, one for each computer.
#[derive(Clone)]
pub struct Far {
    endpoint: Endpoint,
    ways: Arc<Mutex<HashMap<EndpointId, Way>>>,
    /// So that ten questions at once don't open ten connections.
    turn: Arc<tokio::sync::Mutex<()>>,
}

impl Far {
    pub fn new(endpoint: Endpoint) -> Self {
        Self { endpoint, ways: Arc::default(), turn: Arc::default() }
    }

    fn known(&self, id: EndpointId) -> Option<(Connection, bool)> {
        let mut ways = self.ways.lock().unwrap();
        let way = ways.get_mut(&id)?;
        if way.connection.close_reason().is_some() {
            ways.remove(&id);
            return None;
        }
        let fresh = way.used.elapsed() < QUIET;
        way.used = Instant::now();
        Some((way.connection.clone(), fresh))
    }

    async fn way(&self, id: EndpointId, relay: Option<RelayUrl>) -> Result<Connection, Wrong> {
        if let Some((connection, true)) = self.known(id) {
            return Ok(connection);
        }
        let _turn = self.turn.lock().await;
        if let Some((connection, fresh)) = self.known(id) {
            if fresh || matches!(timeout(PING, ping(&connection)).await, Ok(Ok(()))) {
                return Ok(connection);
            }
            connection.close(0u32.into(), b"silent");
            self.ways.lock().unwrap().remove(&id);
        }
        let mut address = EndpointAddr::new(id);
        if let Some(relay) = relay {
            address = address.with_relay_url(without_dot(&relay));
        }
        let connection = timeout(REACH, self.endpoint.connect(address, NAME)).await??;
        let way = Way { connection: connection.clone(), used: Instant::now() };
        self.ways.lock().unwrap().insert(id, way);
        Ok(connection)
    }

    /// Begins a question. Its content goes into the first of the two, and what [`answer`] gives comes out of the other.
    pub async fn ask(
        &self,
        id: EndpointId,
        relay: Option<RelayUrl>,
        question: &Question,
    ) -> Result<(SendStream, RecvStream), Wrong> {
        let connection = self.way(id, relay).await?;
        let (mut there, back) = connection.open_bi().await?;
        say(&mut there, question).await?;
        Ok((there, back))
    }

    /// Whether the other computer closed the way because it doesn't know this device.
    pub fn refused(&self, id: EndpointId) -> bool {
        let ways = self.ways.lock().unwrap();
        let why = ways.get(&id).and_then(|way| way.connection.close_reason());
        matches!(why, Some(ConnectionError::ApplicationClosed(why)) if why.error_code == NOT_LET_IN.into())
    }

    /// Whether it goes straight to the other computer, and not over a relay. Nothing when there is no connection.
    pub fn straight(&self, id: EndpointId) -> Option<bool> {
        let ways = self.ways.lock().unwrap();
        let way = ways.get(&id).filter(|way| way.connection.close_reason().is_none())?;
        Some(is_straight(&way.connection))
    }
}

pub fn is_straight(connection: &Connection) -> bool {
    connection.paths().iter().any(|path| path.is_selected() && path.is_ip())
}

async fn ping(connection: &Connection) -> Result<(), Wrong> {
    let (mut there, mut back) = connection.open_bi().await?;
    say(&mut there, &Question { method: "PING".into(), path: String::new(), headers: vec![] }).await?;
    there.finish()?;
    hear::<Answer>(&mut back).await?;
    Ok(())
}
