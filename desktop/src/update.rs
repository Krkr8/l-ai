//! Looks for a newer version, and puts it in the place of this one when the person says so. What was fetched has to be
//! signed with the key that belongs to L-Ai, wherever it came from.

use crate::{RESTART, engine::Engine};
use serde_json::json;
use std::sync::{Mutex, atomic::Ordering};
use tauri::{AppHandle, Manager};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

#[derive(Default)]
pub struct Found(Mutex<Option<Update>>);

fn tell(app: &AppHandle, state: &str, more: serde_json::Value) {
    let mut update = json!({ "state": state });
    if let (Some(all), Some(more)) = (update.as_object_mut(), more.as_object()) {
        all.extend(more.clone());
    }
    app.state::<Engine>().tell(json!({ "shell": { "update": update } }));
}

pub fn look(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        match find(&app).await {
            Ok(Some(update)) => {
                let about =
                    json!({ "version": update.version, "notes": update.body, "by_hand": !can_replace(&app) });
                *app.state::<Found>().0.lock().unwrap() = Some(update);
                tell(&app, "found", about);
            }
            Ok(None) => tell(&app, "newest", json!({})),
            Err(error) => {
                eprintln!("couldn't look for a newer version: {error}");
                tell(&app, "unreachable", json!({}));
            }
        }
    });
}

async fn find(app: &AppHandle) -> Result<Option<Update>, Error> {
    let ending = app.clone();
    let mut updater = app.updater_builder().on_before_exit(move || ending.state::<Engine>().end());
    // For tests. The signature is checked all the same, so this can't bring anything foreign in.
    if let Some(address) = std::env::var("L_AI_UPDATES").ok().and_then(|text| text.parse().ok()) {
        updater = updater.endpoints(vec![address])?;
    }
    updater.build()?.check().await
}

/// A package of the system is the system's to replace. There the page offers the download.
#[cfg(target_os = "linux")]
fn can_replace(app: &AppHandle) -> bool {
    app.env().appimage.is_some()
}

#[cfg(not(target_os = "linux"))]
fn can_replace(_: &AppHandle) -> bool {
    cfg!(windows)
}

pub fn install(app: &AppHandle) {
    let Some(update) = app.state::<Found>().0.lock().unwrap().clone() else { return };
    if !can_replace(app) {
        return;
    }
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let about = json!({ "version": update.version, "notes": update.body, "by_hand": false });
        let say = |state: &str, more: serde_json::Value| {
            let mut all = about.clone();
            all.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
            tell(&app, state, all);
        };
        say("fetching", json!({ "part": 0 }));
        let (mut came, mut told) = (0, 0);
        let fetched = update
            .download(
                |size, total| {
                    came += size as u64;
                    let part = total.map_or(0, |total| came * 100 / total.max(1));
                    if part > told {
                        told = part;
                        say("fetching", json!({ "part": part }));
                    }
                },
                || say("installing", json!({})),
            )
            .await;
        // On Windows this ends the app, and the installer opens the new one.
        let done = fetched.and_then(|content| {
            if !is_for(&update.signature, &update.version) {
                return Err(Error::SignatureUtf8("it belongs to another version".into()));
            }
            update.install(content)
        });
        match done {
            Ok(()) => {
                RESTART.store(true, Ordering::SeqCst);
                app.exit(0);
            }
            Err(error) => {
                eprintln!("the newer version wasn't installed: {error}");
                let why = match error {
                    Error::Minisign(_) | Error::Base64(_) | Error::SignatureUtf8(_) => "not_signed",
                    Error::Reqwest(_) | Error::Network(_) => "unreachable",
                    _ => "failed",
                };
                say("failed", json!({ "why": why }));
            }
        }
    });
}

/// Whether the file was signed as this version. Otherwise an old one, with its old mistakes, could be handed out as new.
/// The note with its name is signed too, and that was checked with the file.
fn is_for(signature: &str, version: &str) -> bool {
    use base64::{Engine, prelude::BASE64_STANDARD};
    let text = BASE64_STANDARD.decode(signature).ok().and_then(|text| String::from_utf8(text).ok());
    text.unwrap_or_default()
        .lines()
        .filter_map(|line| line.strip_prefix("trusted comment:"))
        .any(|note| note.contains(&format!("file:L-Ai_{version}_")))
}

#[cfg(test)]
mod tests {
    use super::is_for;
    use base64::{Engine, prelude::BASE64_STANDARD};

    #[test]
    fn an_old_version_is_not_a_new_one() {
        let signed = BASE64_STANDARD.encode(
            "untrusted comment: signature from tauri secret key\nRUS\ntrusted comment: timestamp:1\tfile:L-Ai_1.2.0_x64-setup.exe\nabc",
        );
        assert!(is_for(&signed, "1.2.0"));
        assert!(!is_for(&signed, "1.3.0"));
        assert!(!is_for("what?", "1.2.0"));
    }
}
