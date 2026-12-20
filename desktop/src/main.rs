//! The window around the engine. It starts the engine, shows its page and ends it again.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod notice;
mod outside;

use engine::{Engine, Event};
use std::sync::{
    Arc, Mutex,
    atomic::{AtomicBool, Ordering},
};
use tauri::{
    AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder,
    webview::{NewWindowResponse, PageLoadEvent},
};

const MAIN: &str = "main";

/// Whether to open again after ending, as the version that is installed by then.
static RESTART: AtomicBool = AtomicBool::new(false);

/// Where the engine answers right now. The window may not show anything else.
type Home = Arc<Mutex<Option<Url>>>;

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            // A newer version was installed while this one kept running: make room for it.
            if engine::installed_version(app).is_some_and(|found| found != env!("CARGO_PKG_VERSION")) {
                RESTART.store(true, Ordering::SeqCst);
                app.exit(0);
                return;
            }
            bring_forward(app);
        }))
        .setup(|app| {
            let handle = app.handle().clone();
            let home = Home::default();
            app.manage(Engine::start(app.handle(), move |event| on_engine(&handle, &home, event))?);
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the window system didn't start");
    app.run(|app, event| {
        if let RunEvent::Exit = event {
            app.state::<Engine>().end();
            if RESTART.load(Ordering::SeqCst) {
                // In this order: the new one would otherwise find us still here, and end itself.
                tauri_plugin_single_instance::destroy(app);
                if let Ok(program) = tauri::process::current_binary(&app.env()) {
                    let _ = std::process::Command::new(program).spawn();
                }
            }
        }
    });
}

fn bring_forward(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// Says that a message came by itself, unless the person is looking at the window anyway.
fn tell_quietly(app: &AppHandle, title: String, text: String) {
    let window = app.get_webview_window(MAIN);
    if window
        .is_some_and(|window| window.is_focused().unwrap_or(false) && window.is_visible().unwrap_or(true))
    {
        return;
    }
    let app = app.clone();
    notice::show(app.config().identifier.clone(), title, text, move |token| {
        let app = app.clone();
        let _ = app.clone().run_on_main_thread(move || {
            let Some(window) = app.get_webview_window(MAIN) else { return };
            let _ = window.eval("location.hash = '#/today'");
            #[cfg(target_os = "linux")]
            if let (Some(token), Ok(window)) = (token, window.gtk_window()) {
                gtk::prelude::GtkWindowExt::set_startup_id(&window, &token); // Wayland lets it come forward with this
            }
            #[cfg(not(target_os = "linux"))]
            let _: Option<String> = token;
            bring_forward(&app);
        });
    });
}

fn on_engine(app: &AppHandle, home: &Home, event: Event) {
    let target = match event {
        Event::Ready(address) => {
            *home.lock().unwrap() = Some(address.clone());
            WebviewUrl::External(address)
        }
        Event::Open(address) => {
            outside::open(address.as_str());
            return;
        }
        Event::Notice { title, text } => {
            let app = app.clone();
            let _ = app.clone().run_on_main_thread(move || tell_quietly(&app, title, text));
            return;
        }
        Event::InUse => WebviewUrl::App("in-use.html".into()),
        Event::NewerData => WebviewUrl::App("newer-data.html".into()),
        Event::Failed => WebviewUrl::App("failed.html".into()),
    };
    let (app, home) = (app.clone(), home.clone());
    let _ = app.clone().run_on_main_thread(move || show(&app, &home, target));
}

fn show(app: &AppHandle, home: &Home, target: WebviewUrl) {
    if let Some(window) = app.get_webview_window(MAIN) {
        // The engine was started again: the page signs in with its new ticket.
        if let WebviewUrl::External(address) = target {
            let _ = window.navigate(address);
        }
        return;
    }
    let home = home.clone();
    let window = WebviewWindowBuilder::new(app, MAIN, target)
        .title("L-Ai")
        .inner_size(1180.0, 800.0)
        .min_inner_size(360.0, 480.0)
        .center()
        .visible(false)
        .disable_drag_drop_handler() // files are dropped on the page itself
        .on_navigation(move |url| is_ours(url, home.lock().unwrap().as_ref()))
        .on_new_window(|url, _| {
            if matches!(url.scheme(), "http" | "https" | "mailto") {
                outside::open(url.as_str());
            }
            NewWindowResponse::Deny
        })
        .on_page_load(|window, load| {
            if load.event() == PageLoadEvent::Finished {
                let _ = window.show();
            }
        })
        .build();
    if let Err(error) = window {
        eprintln!("the window didn't open: {error}");
        app.exit(1);
    }
}

fn is_ours(url: &Url, home: Option<&Url>) -> bool {
    home.is_some_and(|home| url.origin() == home.origin())
        || url.scheme() == "tauri"
        || (url.scheme() == "http" && url.host_str() == Some("tauri.localhost"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_our_own_page_is_shown() {
        let home: Url = "http://127.0.0.1:8750/login?ticket=x".parse().unwrap();
        let ours = |url: &str| is_ours(&url.parse().unwrap(), Some(&home));
        assert!(ours("http://127.0.0.1:8750/"));
        assert!(ours("tauri://localhost/failed.html"));
        assert!(!ours("http://127.0.0.1:8751/"));
        assert!(!ours("https://example.com/"));
        assert!(!ours("http://tauri.localhost.example.com/"));
        assert!(!is_ours(&"http://127.0.0.1:8750/".parse().unwrap(), None));
    }
}
