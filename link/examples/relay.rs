//! A relay on this computer for the tests, which need no internet then: `cargo run --example relay -- PORT`
use iroh_relay::server::{RelayConfig, Server, ServerConfig};
use std::net::Ipv4Addr;

#[tokio::main]
async fn main() {
    let port = std::env::args().nth(1).and_then(|port| port.parse().ok()).unwrap_or(0);
    let mut config = ServerConfig::default();
    config.relay = Some(RelayConfig::new((Ipv4Addr::LOCALHOST, port)));
    let server = Server::spawn(config).await.expect("the relay didn't start");
    println!("http://{}", server.http_addr().expect("it has an address"));
    std::future::pending::<()>().await;
}
