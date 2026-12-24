//! The program that the engine starts beside itself, as soon as a device was added or this computer is a window to
//! another one. They talk in lines of JSON, and when the engine is gone, this ends too.

use bytes::Bytes;
use http_body_util::{BodyExt, Full, StreamBody, combinators::UnsyncBoxBody};
use hyper::body::{Body as _, Frame, Incoming};
use hyper::{Request, Response, StatusCode, service::service_fn};
use hyper_util::rt::TokioIo;
use iroh::endpoint::{Connection, RecvStream, SendStream};
use iroh::{Endpoint, EndpointId, RelayUrl, SecretKey};
use l_ai_link::far::{Far, is_straight};
use l_ai_link::{Answer, NOT_LET_IN, Question, Wrong, chosen, endpoint, hear, say};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::convert::Infallible;
use std::net::Ipv4Addr;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::net::{TcpListener, TcpStream};

/// What a device may say about its request. The engine adds the rest by itself.
const PASSED_ON: [&str; 8] = [
    "accept",
    "accept-encoding",
    "accept-language",
    "content-length",
    "content-type",
    "if-none-match",
    "last-event-id",
    "range",
];
/// Whatever the engine says, except what is only about its connection with us.
const KEPT: [&str; 3] = ["connection", "keep-alive", "transfer-encoding"];
const PART: usize = 64 * 1024;

#[derive(Deserialize)]
struct Wishes {
    /// This computer's own key, in hex.
    key: String,
    /// Only the engine knows it, so no other program on this computer can use this one or pretend to be it.
    secret: String,
    /// The port that the engine listens on.
    engine: u16,
    relay: Option<RelayUrl>,
    #[serde(flatten)]
    door: Door,
}

/// Who may come in. While a new device is awaited, that is anybody, and the engine asks for the code.
#[derive(Default, Deserialize)]
struct Door {
    #[serde(default)]
    let_in: HashSet<EndpointId>,
    #[serde(default)]
    awaiting: bool,
}

impl Door {
    fn lets(&self, id: &EndpointId) -> bool {
        self.awaiting || self.let_in.contains(id)
    }
}

struct Here {
    secret: String,
    engine: u16,
    door: Mutex<Door>,
    /// The connections of each device, by a number of their own.
    inside: Mutex<HashMap<usize, Connection>>,
}

fn tell(what: Value) {
    println!("{what}");
}

#[tokio::main]
async fn main() -> Result<(), Wrong> {
    let mut lines = BufReader::new(tokio::io::stdin()).lines();
    let first = lines.next_line().await?.ok_or("nothing was said")?;
    let wishes: Wishes = serde_json::from_str(&first)?;
    let key: SecretKey = wishes.key.parse()?;
    let endpoint = endpoint(key, wishes.relay).bind().await?;
    let here = Arc::new(Here {
        secret: wishes.secret,
        engine: wishes.engine,
        door: Mutex::new(wishes.door),
        inside: Mutex::default(),
    });
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).await?;
    tell(json!({ "id": endpoint.id().to_string(), "port": listener.local_addr()?.port() }));
    tokio::spawn(let_devices_in(endpoint.clone(), here.clone()));
    tokio::spawn(ask_for_engine(listener, Far::new(endpoint.clone()), here.clone()));
    tokio::spawn(watch_relay(endpoint.clone()));
    while let Ok(Some(line)) = lines.next_line().await {
        let Ok(door) = serde_json::from_str::<Door>(&line) else { continue };
        *here.door.lock().unwrap() = door;
        let door = here.door.lock().unwrap();
        for connection in here.inside.lock().unwrap().values() {
            if !door.lets(&connection.remote_id()) {
                connection.close(NOT_LET_IN.into(), b"removed");
            }
        }
    }
    let _ = tokio::time::timeout(Duration::from_millis(300), endpoint.close()).await;
    std::process::exit(0); // reading from the engine would hold it back
}

/// Where this computer can be found right now. Without a relay, nobody finds it from outside.
async fn watch_relay(endpoint: Endpoint) {
    let mut told: Option<Option<RelayUrl>> = None;
    let mut before = None;
    loop {
        let relay = endpoint.addr().relay_urls().next().cloned();
        if told.as_ref() != Some(&relay) {
            tell(json!({ "relay": relay.as_ref().map(ToString::to_string) }));
            if let Some(relay) = &relay {
                chosen(&endpoint, relay, before.replace(relay.clone()).as_ref()).await;
            }
            told = Some(relay);
        }
        tokio::time::sleep(Duration::from_millis(500)).await;
    }
}

// --- the devices that come here

async fn let_devices_in(endpoint: Endpoint, here: Arc<Here>) {
    let mut number = 0;
    while let Some(coming) = endpoint.accept().await {
        let here = here.clone();
        number += 1;
        tokio::spawn(async move {
            let Ok(Ok(connection)) = tokio::time::timeout(Duration::from_secs(15), coming).await else {
                return;
            };
            let id = connection.remote_id();
            if !here.door.lock().unwrap().lets(&id) {
                return connection.close(NOT_LET_IN.into(), b"not let in");
            }
            here.inside.lock().unwrap().insert(number, connection.clone());
            let watching = tokio::spawn(watch(connection.clone()));
            while let Ok((back, question)) = connection.accept_bi().await {
                let here = here.clone();
                tokio::spawn(async move {
                    if let Err(problem) = pass_on(&here, id, question, back).await {
                        eprintln!("a question wasn't answered: {problem}");
                    }
                });
            }
            watching.abort();
            here.inside.lock().unwrap().remove(&number);
            let still = here.inside.lock().unwrap().values().any(|one| one.remote_id() == id);
            if !still {
                tell(json!({ "device": id.to_string(), "here": false }));
            }
        });
    }
}

/// Says that a device is there, and whether straight or over a relay.
async fn watch(connection: Connection) {
    let mut told = None;
    loop {
        let straight = is_straight(&connection);
        if told != Some(straight) {
            tell(json!({ "device": connection.remote_id().to_string(), "here": true, "straight": straight }));
            told = Some(straight);
        }
        tokio::time::sleep(Duration::from_secs(1)).await;
    }
}

async fn pass_on(
    here: &Here,
    id: EndpointId,
    mut question: RecvStream,
    mut back: SendStream,
) -> Result<(), Wrong> {
    let asked: Question = tokio::time::timeout(Duration::from_secs(20), hear(&mut question)).await??;
    if asked.method == "PING" {
        say(&mut back, &Answer { status: 200, headers: vec![] }).await?;
        return Ok(back.finish()?);
    }
    let socket = TcpStream::connect((Ipv4Addr::LOCALHOST, here.engine)).await?;
    let (mut engine, connection) = hyper::client::conn::http1::handshake(TokioIo::new(socket)).await?;
    tokio::spawn(connection);
    let mut request = Request::builder()
        .method(asked.method.as_str())
        .uri(&asked.path)
        .header("host", format!("127.0.0.1:{}", here.engine))
        .header("l-ai-link", &here.secret)
        .header("l-ai-device", id.to_string());
    let mut content = false;
    for (name, value) in &asked.headers {
        let name = name.to_ascii_lowercase();
        if PASSED_ON.contains(&name.as_str()) {
            content |= name == "content-length" && value != "0";
            request = request.header(name, value);
        }
    }
    content |= !matches!(asked.method.as_str(), "GET" | "HEAD" | "DELETE");
    let body = if content { stream(question) } else { nothing() };
    let answer = engine.send_request(request.body(body)?).await?;
    let headers = answer
        .headers()
        .iter()
        .filter(|(name, _)| !KEPT.contains(&name.as_str()))
        .filter_map(|(name, value)| Some((name.to_string(), value.to_str().ok()?.to_owned())))
        .collect();
    say(&mut back, &Answer { status: answer.status().as_u16(), headers }).await?;
    let mut body = answer.into_body();
    let gone = back.stopped();
    tokio::pin!(gone);
    loop {
        // A device that closes the page doesn't say more than that it stops listening.
        let frame = tokio::select! {
            frame = body.frame() => frame,
            _ = &mut gone => return Ok(()),
        };
        match frame {
            None => return Ok(back.finish()?),
            Some(Ok(frame)) => {
                if let Ok(part) = frame.into_data() {
                    back.write_all(&part).await?;
                }
            }
            Some(Err(problem)) => {
                let _ = back.reset(1u32.into()); // so that half of a file doesn't look like all of it
                return Err(problem.into());
            }
        }
    }
}

// --- the engine that asks another computer

type Content = UnsyncBoxBody<Bytes, Wrong>;

fn nothing() -> Content {
    whole(Bytes::new())
}

fn whole(content: Bytes) -> Content {
    Full::new(content).map_err(|never| match never {}).boxed_unsync()
}

fn stream(from: RecvStream) -> Content {
    let parts = n0_future::stream::unfold(Some(from), |from| async move {
        let mut from = from?;
        match from.read_chunk(PART).await {
            Ok(None) => None,
            Ok(Some(part)) => Some((Ok(Frame::data(part)), Some(from))),
            Err(problem) => Some((Err(problem.into()), None)),
        }
    });
    BodyExt::boxed_unsync(StreamBody::new(parts))
}

async fn ask_for_engine(listener: TcpListener, far: Far, here: Arc<Here>) {
    loop {
        let Ok((socket, _)) = listener.accept().await else { continue };
        let (far, here) = (far.clone(), here.clone());
        tokio::spawn(async move {
            let answer = service_fn(move |request| {
                let (far, here) = (far.clone(), here.clone());
                async move {
                    Ok::<_, Infallible>(match ask(&far, &here, request).await {
                        Ok(answer) => answer,
                        Err(problem) => {
                            eprintln!("the other computer: {problem}");
                            let said = Bytes::from_static(br#"{"problem":"engine_away"}"#);
                            Response::builder().status(StatusCode::BAD_GATEWAY).body(whole(said)).unwrap()
                        }
                    })
                }
            });
            let _ = hyper::server::conn::http1::Builder::new()
                .half_close(false)
                .serve_connection(TokioIo::new(socket), answer)
                .await;
        });
    }
}

fn same(one: &str, other: &str) -> bool {
    one.len() == other.len() && one.bytes().zip(other.bytes()).fold(0, |all, (a, b)| all | (a ^ b)) == 0
}

async fn ask(far: &Far, here: &Here, request: Request<Incoming>) -> Result<Response<Content>, Wrong> {
    let header = |name: &str| request.headers().get(name).and_then(|value| value.to_str().ok());
    if !header("l-ai-link").is_some_and(|secret| same(secret, &here.secret)) {
        return Ok(Response::builder().status(StatusCode::FORBIDDEN).body(nothing())?);
    }
    let to: EndpointId = header("l-ai-to").ok_or("to whom?")?.parse()?;
    let relay = header("l-ai-relay").map(str::parse).transpose()?;
    if request.uri().path() == "/straight" {
        let said = Bytes::from(json!({ "straight": far.straight(to) }).to_string());
        return Ok(Response::new(whole(said)));
    }
    let question = Question {
        method: request.method().to_string(),
        path: request.uri().path_and_query().map_or("/", |path| path.as_str()).to_owned(),
        headers: request
            .headers()
            .iter()
            .filter(|(name, _)| PASSED_ON.contains(&name.as_str()))
            .filter_map(|(name, value)| Some((name.to_string(), value.to_str().ok()?.to_owned())))
            .collect(),
    };
    let (mut there, mut back) = far.ask(to, relay, &question).await?;
    let mut body = request.into_body();
    let sending = async {
        while !body.is_end_stream() {
            let Some(frame) = body.frame().await else { break };
            if let Ok(part) = frame?.into_data() {
                there.write_all(&part).await?;
            }
        }
        there.finish()?;
        Ok::<_, Wrong>(())
    };
    // The answer may come before everything was sent, for example that it is too big.
    let answer = {
        let mut hearing = std::pin::pin!(hear::<Answer>(&mut back));
        tokio::select! {
            answer = &mut hearing => answer?,
            _ = sending => hearing.await?,
        }
    };
    let mut response = Response::builder().status(answer.status);
    for (name, value) in &answer.headers {
        response = response.header(name, value);
    }
    Ok(response.body(stream(back))?)
}
