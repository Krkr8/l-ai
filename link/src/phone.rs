//! For the page on the phone. A browser can only use a relay, never the straight way.

use crate::far::Far;
use crate::{Answer, Question, Wrong, endpoint, hear};
use iroh::endpoint::RecvStream;
use iroh::{EndpointId, RelayUrl, SecretKey};
use js_sys::Uint8Array;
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
        let (mut there, mut back) =
            self.far.ask(self.to, self.relay.clone(), &question).await.map_err(wrong)?;
        if let Some(content) = content {
            there.write_all(&content).await.map_err(wrong)?;
        }
        there.finish().map_err(wrong)?;
        let answer: Answer = hear(&mut back).await.map_err(wrong)?;
        let line = serde_json::to_string(&answer).map_err(wrong)?;
        Ok(Heard { line, back: Some(back) })
    }
}

#[wasm_bindgen]
pub struct Heard {
    line: String,
    back: Option<RecvStream>,
}

#[wasm_bindgen]
impl Heard {
    #[wasm_bindgen(getter)]
    pub fn line(&self) -> String {
        self.line.clone()
    }

    /// The next part of the content, and nothing at its end.
    pub async fn next(&mut self) -> Result<Option<Uint8Array>, JsError> {
        let Some(back) = self.back.as_mut() else { return Ok(None) };
        match back.read_chunk(PART).await.map_err(wrong)? {
            Some(part) => Ok(Some(Uint8Array::from(&part[..]))),
            None => {
                self.back = None;
                Ok(None)
            }
        }
    }

    pub fn stop(&mut self) {
        self.back = None;
    }
}
