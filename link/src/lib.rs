//! L-Ai's own way between the person's devices. They find each other by their keys, through iroh, and everything
//! between them is encrypted from one end to the other. What goes over it are the same requests that the page always
//! sends: one stream for each, a line about it first and then its content, and the answer comes back the same way.
//!
//! Who may come in is decided by the engine. This only carries.

pub mod far;
#[cfg(target_family = "wasm")]
mod phone;

use iroh::endpoint::{Builder, QuicTransportConfig, RecvStream, SendStream, VarInt, presets};
use iroh::{Endpoint, RelayMode, RelayUrl, SecretKey};
use serde::{Deserialize, Serialize};

pub const NAME: &[u8] = b"l-ai/1";
/// Nothing that the page asks has more to say about itself.
const LONGEST: usize = 64 * 1024;

/// How long the other side may be silent, in milliseconds. Every five seconds each says that it is still there.
const SILENT: u32 = 12_000;
/// Why a connection was closed: this device isn't on the list, or not any more.
pub const NOT_LET_IN: u32 = 1;

pub type Wrong = Box<dyn std::error::Error + Send + Sync>;

/// What stands before the content, on the way there.
#[derive(Debug, Serialize, Deserialize)]
pub struct Question {
    pub method: String,
    pub path: String,
    #[serde(default)]
    pub headers: Vec<(String, String)>,
}

/// The same on the way back.
#[derive(Debug, Serialize, Deserialize)]
pub struct Answer {
    pub status: u16,
    #[serde(default)]
    pub headers: Vec<(String, String)>,
}

pub async fn say(to: &mut SendStream, what: &impl Serialize) -> Result<(), Wrong> {
    let line = serde_json::to_vec(what)?;
    to.write_all(&u32::try_from(line.len())?.to_be_bytes()).await?;
    to.write_all(&line).await?;
    Ok(())
}

pub async fn hear<T: for<'a> Deserialize<'a>>(from: &mut RecvStream) -> Result<T, Wrong> {
    let mut length = [0; 4];
    from.read_exact(&mut length).await?;
    let length = u32::from_be_bytes(length) as usize;
    if length > LONGEST {
        return Err("too long".into());
    }
    let mut line = vec![0; length];
    from.read_exact(&mut line).await?;
    Ok(serde_json::from_slice(&line)?)
}

/// With a relay of the person's own, nobody else is asked for anything. Otherwise it is the public ones of iroh's
/// makers, who also keep the list that says at which of them a key is found.
pub fn endpoint(key: SecretKey, relay: Option<RelayUrl>) -> Builder {
    let builder = match relay {
        Some(relay) => Endpoint::builder(presets::Minimal).relay_mode(RelayMode::custom([relay])),
        None => Endpoint::builder(presets::N0),
    };
    let quic = QuicTransportConfig::builder().max_idle_timeout(Some(VarInt::from_u32(SILENT).into())).build();
    builder.secret_key(key).alpns(vec![NAME.to_vec()]).transport_config(quic)
}
