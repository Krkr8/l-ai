//! For the page on the phone. A browser can only use a relay, never the straight way.

use crate::far::Far;
use crate::{Answer, Question, Wrong, endpoint, hear};
use iroh::endpoint::RecvStream;
use iroh::{EndpointId, RelayUrl, SecretKey};
use js_sys::Uint8Array;
use tokio::sync::{Mutex, Notify};
use wasm_bindgen::prelude::*;

const PART: usize = 64 * 1024;

fn wrong(problem: impl Into<Wrong>) -> JsError {
    JsError::new(&problem.into().to_string())
}

/// A new key of a device, which it keeps from then on.
#[wasm_bindgen]
pub fn new_key() -> String {
    SecretKey::generate().to_bytes().iter().map(|byte| format!("{byte:02x}")).collect()
}

#[wasm_bindgen]
pub struct Link {
    far: Far,
    to: EndpointId,
    relay: Option<RelayUrl>,
}

#[wasm_bindgen]
impl Link {
    /// [relay] is where the computer was found when it made the code. [own] says that it is a relay of the person's own.
    pub async fn open(key: &str, to: &str, relay: Option<String>, own: bool) -> Result<Link, JsError> {
        let key: SecretKey = key.parse().map_err(wrong)?;
        let to = to.parse().map_err(wrong)?;
        let relay: Option<RelayUrl> = relay.map(|relay| relay.parse()).transpose().map_err(wrong)?;
        let endpoint = endpoint(key, relay.clone().filter(|_| own)).bind().await.map_err(wrong)?;
        Ok(Link { far: Far::new(endpoint), to, relay })
    }

    /// [question] and what comes back first are the same lines as everywhere.
    pub async fn ask(&self, question: &str, content: Option<Vec<u8>>) -> Result<Heard, JsError> {
        let question: Question = serde_json::from_str(question).map_err(wrong)?;
        self.answer(&question, content).await.map_err(|problem| {
            if self.far.refused(self.to) { JsError::new("not let in") } else { wrong(problem) }
        })
    }

    async fn answer(&self, question: &Question, content: Option<Vec<u8>>) -> Result<Heard, Wrong> {
        let (mut there, mut back) = self.far.ask(self.to, self.relay.clone(), question).await?;
        if let Some(content) = content {
            there.write_all(&content).await?;
        }
        there.finish()?;
        let answer: Answer = hear(&mut back).await?;
        let line = serde_json::to_string(&answer)?;
        Ok(Heard { line, back: Mutex::new(Some(back)), stopped: Notify::new() })
    }
}

#[wasm_bindgen]
pub struct Heard {
    line: String,
    back: Mutex<Option<RecvStream>>,
    stopped: Notify,
}

#[wasm_bindgen]
impl Heard {
    #[wasm_bindgen(getter)]
    pub fn line(&self) -> String {
        self.line.clone()
    }

    /// The next part of the content, and nothing at its end.
    pub async fn next(&self) -> Result<Option<Uint8Array>, JsError> {
        let mut back = self.back.lock().await;
        let Some(from) = back.as_mut() else { return Ok(None) };
        let part = tokio::select! {
            part = from.read_chunk(PART) => part.map_err(wrong)?,
            () = self.stopped.notified() => None,
        };
        if part.is_none() {
            *back = None; // the other side hears that nobody listens any more
        }
        Ok(part.map(|part| Uint8Array::from(&part[..])))
    }

    /// Also while the next part is awaited.
    pub fn stop(&self) {
        self.stopped.notify_one();
        if let Ok(mut back) = self.back.try_lock() {
            *back = None;
        }
    }
}
