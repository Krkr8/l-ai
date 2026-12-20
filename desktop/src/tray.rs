//! The small icon beside the clock.

use crate::{engine::Engine, windows};
use serde_json::{Value, json};
use std::sync::Mutex;
use tauri::{
    AppHandle, Manager, Wry,
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIcon, TrayIconBuilder, TrayIconEvent},
};

/// The entries that can change later.
struct Entries {
    all: [(&'static str, MenuItem<Wry>); 3],
    pause: CheckMenuItem<Wry>,
    _icon: TrayIcon, // it is gone when this is dropped
}

#[derive(Default)]
pub struct Tray(Mutex<Option<Entries>>);

/// Shows the icon, or brings its words up to date. False when this desktop has no place for it.
pub fn update(app: &AppHandle, words: &Value, paused: bool) -> bool {
    let state = app.state::<Tray>();
    let mut known = state.0.lock().unwrap();
    let word = |name: &str| words[name].as_str().unwrap_or(name).to_owned();
    if let Some(entries) = &*known {
        for (name, entry) in &entries.all {
            let _ = entry.set_text(word(name));
        }
        let _ = entries.pause.set_text(word("pause"));
        let _ = entries.pause.set_checked(paused);
        return true;
    }
    if !has_a_place() {
        return false;
    }
    // On Linux the library for it may be missing, and it doesn't take that calmly.
    let made = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| build(app, &word, paused)));
    *known = match made {
        Ok(Ok(entries)) => Some(entries),
        Ok(Err(error)) => {
            eprintln!("no icon beside the clock: {error}");
            None
        }
        Err(_) => None,
    };
    known.is_some()
}

fn build(app: &AppHandle, word: &dyn Fn(&str) -> String, paused: bool) -> tauri::Result<Entries> {
    let entry = |name: &'static str| MenuItem::with_id(app, name, word(name), true, None::<&str>);
    let (open, new, quit) = (entry("open")?, entry("new")?, entry("quit")?);
    let pause = CheckMenuItem::with_id(app, "pause", word("pause"), true, paused, None::<&str>)?;
    let line = || PredefinedMenuItem::separator(app);
    let menu = Menu::with_items(app, &[&open, &new, &line()?, &pause, &line()?, &quit])?;
    let mut icon = TrayIconBuilder::with_id("l-ai")
        .tooltip("L-Ai")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => windows::forward(app, None, None),
            "new" => windows::forward(app, Some("#/"), None),
            "pause" => app.state::<Engine>().tell(json!({ "pause": true })),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|icon, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                windows::forward(icon.app_handle(), None, None);
            }
        });
    if let Some(image) = app.default_window_icon() {
        icon = icon.icon(image.clone());
    }
    let icon = icon.build(app)?;
    Ok(Entries { all: [("open", open), ("new", new), ("quit", quit)], pause, _icon: icon })
}

/// Some Linux desktops have no place for such icons, and the library doesn't say so.
#[cfg(target_os = "linux")]
fn has_a_place() -> bool {
    use zbus::blocking::{Connection, fdo::DBusProxy};
    let asked = || -> zbus::Result<bool> {
        let bus = DBusProxy::new(&Connection::session()?)?;
        Ok(bus.name_has_owner("org.kde.StatusNotifierWatcher".try_into()?)?)
    };
    asked().unwrap_or(false)
}

#[cfg(not(target_os = "linux"))]
fn has_a_place() -> bool {
    true
}
