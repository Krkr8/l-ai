//! The quick box: a small L-Ai over any other window. It is ready before it is wanted, so that it comes at once.

use crate::{engine::Engine, mend, windows};
use serde_json::json;
use std::sync::{
    Mutex,
    atomic::{AtomicBool, Ordering},
};
use tauri::{
    AppHandle, LogicalSize, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
    webview::PageLoadEvent,
};

pub const QUICK: &str = "quick";
/// On Linux the window has a clear edge, for the shadow and the round corners that the page draws.
const EDGE: f64 = if cfg!(target_os = "linux") { 28.0 } else { 0.0 };
const WIDTH: f64 = 680.0;
const HEIGHT: f64 = 120.0;

#[derive(Default)]
pub struct Quick {
    /// It was asked for before it was ready.
    wanted: AtomicBool,
    #[cfg_attr(target_os = "linux", allow(dead_code))]
    shortcut: Mutex<Option<String>>,
    /// What lets it come forward on Wayland.
    token: Mutex<Option<String>>,
}

/// Comes, or goes when it is there already.
pub fn toggle(app: &AppHandle, token: Option<String>) {
    let ready = app.get_webview_window(QUICK).filter(|_| !mend::fill_if_empty(app, QUICK));
    if let Some(window) = ready {
        if window.is_visible().unwrap_or(false) && window.is_focused().unwrap_or(false) {
            hide(app);
        } else {
            // It lies behind another window. Wayland lets only a window that opens come to the front by itself.
            if cfg!(target_os = "linux") && window.is_visible().unwrap_or(false) {
                let _ = window.hide();
            }
            show(&window, token);
        }
        return;
    }
    let state = app.state::<Quick>();
    state.wanted.store(true, Ordering::SeqCst);
    *state.token.lock().unwrap() = token;
    prepare(app);
}

pub fn is_wanted(app: &AppHandle) -> bool {
    app.state::<Quick>().wanted.load(Ordering::SeqCst)
}

/// Opens its window without showing it.
pub fn prepare(app: &AppHandle) {
    if app.get_webview_window(QUICK).is_none() {
        app.state::<Engine>().tell(json!({ "want": "ticket", "for": QUICK }));
    }
}

pub fn hide(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(QUICK) {
        let _ = window.hide();
    }
}

pub fn close(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(QUICK) {
        let _ = window.destroy();
    }
}

/// The page says how much room it needs, in its own units: they grow with what the person chose.
pub fn resize(app: &AppHandle, height: f64) {
    if let Some(window) = app.get_webview_window(QUICK) {
        let most = window
            .current_monitor()
            .ok()
            .flatten()
            .map_or(700.0, |screen| f64::from(screen.size().height) / screen.scale_factor() * 0.7);
        let zoom = windows::zoom(app);
        let _ = window.set_size(size(height.clamp(60.0, most / zoom), zoom));
    }
}

fn size(height: f64, zoom: f64) -> LogicalSize<f64> {
    LogicalSize::new((WIDTH + 2.0 * EDGE) * zoom, (height + 2.0 * EDGE) * zoom)
}

fn show(window: &WebviewWindow, token: Option<String>) {
    put(window);
    windows::permit(window, token);
    let _ = window.show();
    let _ = window.set_focus();
    let _ = window.eval("dispatchEvent(new Event('quick'))");
}

/// In the upper part of the screen that the mouse is on. On Wayland the desktop chooses the place.
fn put(window: &WebviewWindow) {
    let (Ok(mouse), Ok(screens), Ok(size)) =
        (window.cursor_position(), window.available_monitors(), window.outer_size())
    else {
        return;
    };
    let on = |screen: &&tauri::Monitor| {
        let (at, size) = (screen.position(), screen.size());
        let (x, y) = (mouse.x as i32 - at.x, mouse.y as i32 - at.y);
        x >= 0 && y >= 0 && x < size.width as i32 && y < size.height as i32
    };
    let Some(screen) = screens.iter().find(on).or(screens.first()) else { return };
    let x = screen.position().x + (screen.size().width as i32 - size.width as i32) / 2;
    let y = screen.position().y + screen.size().height as i32 / 5;
    let _ = window.set_position(tauri::PhysicalPosition::new(x, y));
}

/// The engine gave the address that lets this window in.
pub fn open(app: &AppHandle, mut address: Url) {
    address.set_fragment(Some(if EDGE > 0.0 { "/quick/clear" } else { "/quick" }));
    if let Some(window) = app.get_webview_window(QUICK) {
        let _ = window.navigate(address);
        return;
    }
    let handle = app.clone();
    let zoom = windows::zoom(app);
    let first = size(HEIGHT, zoom);
    let mut builder = WebviewWindowBuilder::new(app, QUICK, WebviewUrl::External(address))
        .title("L-Ai quick box")
        .inner_size(first.width, first.height)
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .maximizable(false)
        .minimizable(false)
        .visible(false)
        .disable_drag_drop_handler()
        .on_page_load(move |window, load| {
            let state = handle.state::<Quick>();
            if load.event() == PageLoadEvent::Finished && state.wanted.swap(false, Ordering::SeqCst) {
                let token = state.token.lock().unwrap().take();
                show(&window, token);
            }
        });
    if cfg!(target_os = "linux") {
        builder = builder.transparent(true);
    } else {
        builder = builder.resizable(false);
    }
    match windows::guarded(app, builder).build() {
        Ok(window) => {
            mend::watch(&window);
            let _ = window.set_zoom(zoom);
            let app = app.clone();
            window.on_window_event(move |event| {
                if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    hide(&app);
                }
            });
        }
        Err(error) => eprintln!("the quick box didn't open: {error}"),
    }
}

/// Listens to the keys that bring it. Says how that went.
#[cfg(not(target_os = "linux"))]
pub fn listen(app: &AppHandle, keys: Option<&str>) -> &'static str {
    shortcut(app, keys)
}

/// On Wayland no program may listen to keys that are meant for others. There the desktop starts `l-ai --quick`.
#[cfg(target_os = "linux")]
pub fn listen(app: &AppHandle, keys: Option<&str>) -> &'static str {
    if std::env::var_os("WAYLAND_DISPLAY").is_some() || std::env::var_os("DISPLAY").is_none() {
        return "impossible";
    }
    shortcut(app, keys)
}

fn shortcut(app: &AppHandle, keys: Option<&str>) -> &'static str {
    use tauri_plugin_global_shortcut::{Builder, GlobalShortcutExt, ShortcutState};
    let state = app.state::<Quick>();
    let mut known = state.shortcut.lock().unwrap();
    if app.try_state::<tauri_plugin_global_shortcut::GlobalShortcut<tauri::Wry>>().is_none() {
        let plugin = Builder::new()
            .with_handler(|app, _, event| {
                if event.state() == ShortcutState::Pressed {
                    toggle(app, None);
                }
            })
            .build();
        if let Err(error) = app.plugin(plugin) {
            eprintln!("no keys can be listened to: {error}");
            return "impossible";
        }
    }
    if known.as_deref() == keys && known.is_some() {
        return "works";
    }
    if let Some(old) = known.take() {
        let _ = app.global_shortcut().unregister(old.as_str());
    }
    let Some(keys) = keys else { return "off" };
    match app.global_shortcut().register(keys) {
        Ok(()) => {
            *known = Some(keys.to_owned());
            "works"
        }
        Err(error) => {
            eprintln!("the shortcut {keys} doesn't work: {error}");
            "taken"
        }
    }
}
