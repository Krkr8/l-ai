//! The windows around the engine. It starts the engine, shows its page, and ends it again.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod mend;
mod notice;
mod outside;
mod quick;
mod start;
mod tray;
mod update;
mod windows;

use engine::{Engine, Event};
use serde_json::{Value, json};
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{AppHandle, Manager, RunEvent, WebviewUrl};
use windows::{Desk, MAIN, chosen, word};

/// Whether to open again after ending, as the version that is installed by then.
static RESTART: AtomicBool = AtomicBool::new(false);

fn main() {
    let wishes: Vec<String> = std::env::args().skip(1).collect();
    let wants = |wish: &str| wishes.iter().any(|one| one == wish);
    #[cfg(target_os = "linux")]
    if hand_over() {
        return;
    }
    #[cfg(target_os = "linux")]
    let packed = own_look();
    let (hidden, box_only) = (wants("--hidden") || wants("--quick"), wants("--quick"));
    let quitting = wants("--quit");
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, wishes, _| wished(app, &wishes)))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Desk::default())
        .manage(tray::Tray::default())
        .manage(quick::Quick::default())
        .manage(mend::Mending::default())
        .manage(update::Found::default())
        .setup(move |app| {
            if quitting {
                app.handle().exit(0); // nothing was running
                return Ok(());
            }
            #[cfg(target_os = "linux")]
            if packed {
                use gtk::prelude::GtkSettingsExt;
                if let Some(look) = gtk::Settings::default() {
                    look.set_gtk_theme_name(Some("Adwaita"));
                }
            }
            app.state::<Desk>().hidden.store(hidden, Ordering::SeqCst);
            let handle = app.handle().clone();
            app.manage(Engine::start(app.handle(), move |event| on_engine(&handle, event))?);
            if box_only {
                quick::toggle(app.handle(), token());
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the window system didn't start");
    app.run(|app, event| match event {
        // Without a window it goes on beside the clock, until somebody quits it.
        RunEvent::ExitRequested { code: None, api, .. } => api.prevent_exit(),
        RunEvent::Exit => {
            if let Some(engine) = app.try_state::<Engine>() {
                windows::remember(app);
                engine.end();
            }
            if RESTART.load(Ordering::SeqCst) {
                // In this order: the new one would otherwise find us still here, and end itself.
                tauri_plugin_single_instance::destroy(app);
                if let Ok(program) = start::program(&app.env()) {
                    let _ = std::process::Command::new(program).spawn();
                }
            }
        }
        _ => {}
    });
}

/// An AppImage brings a look of its own for the frame around the page, and sets it in a way that no later choice of
/// light or dark can change. Without that it follows what is chosen.
#[cfg(target_os = "linux")]
fn own_look() -> bool {
    let packed = std::env::var_os("APPDIR").is_some() && std::env::var_os("GTK_THEME").is_some();
    if packed {
        // Nothing else runs yet that could be reading it.
        unsafe { std::env::remove_var("GTK_THEME") };
    }
    packed
}

/// What lets us come forward, when we were started by a click or a key on Wayland.
fn token() -> Option<String> {
    std::env::var("XDG_ACTIVATION_TOKEN").or_else(|_| std::env::var("DESKTOP_STARTUP_ID")).ok()
}

/// When L-Ai runs already, it gets to know what is wanted, and nothing has to be opened here. It is quicker than to
/// find out later, and the quick box has to be quick.
#[cfg(target_os = "linux")]
fn hand_over() -> bool {
    let told = || -> zbus::Result<()> {
        let name = "io.github.krkr8.l-ai.SingleInstance";
        let path = "/io/github/krkr8/l_ai/SingleInstance";
        let mut wishes: Vec<String> = std::env::args().collect();
        wishes.extend(token().map(|token| format!("--token={token}")));
        let bus = zbus::blocking::Connection::session()?;
        bus.call_method(
            Some(name),
            path,
            Some("org.SingleInstance.DBus"),
            "ExecuteCallback",
            &(wishes, "/"),
        )?;
        Ok(())
    };
    told().is_ok()
}

/// L-Ai was started once more.
fn wished(app: &AppHandle, wishes: &[String]) {
    let wants = |wish: &str| wishes.iter().any(|one| one == wish);
    if wants("--quit") {
        app.exit(0);
        return;
    }
    // A newer version was installed while this one kept running: make room for it.
    if engine::installed_version(app).is_some_and(|found| found != env!("CARGO_PKG_VERSION")) {
        RESTART.store(true, Ordering::SeqCst);
        app.exit(0);
        return;
    }
    let token = wishes.iter().find_map(|one| one.strip_prefix("--token=")).map(str::to_owned);
    if wants("--quick") {
        quick::toggle(app, token);
    } else if !wants("--hidden") {
        windows::forward(app, None, token);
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
    say(app, title, text, "#/today");
}

/// A click on it leads to [to].
fn say(app: &AppHandle, title: String, text: String, to: &'static str) {
    let app = app.clone();
    notice::show(app.config().identifier.clone(), title, text, move |token| {
        let app = app.clone();
        let _ = app.clone().run_on_main_thread(move || windows::forward(&app, Some(to), token));
    });
}

/// The first time that the window is closed. Afterwards the person knows.
pub fn say_that_it_stays(app: &AppHandle) {
    if chosen(app, "told") == true {
        return;
    }
    app.state::<Desk>().choices.lock().unwrap()["told"] = true.into();
    app.state::<Engine>().tell(json!({ "shell": { "told": true } }));
    let place = if chosen(app, "tray") == true { "stays_tray" } else { "stays" };
    say(app, word(app, "stays_title"), word(app, place), "#/settings/desktop");
}

fn on_engine(app: &AppHandle, event: Event) {
    let app = app.clone();
    let _ = app.clone().run_on_main_thread(move || match event {
        Event::Ready(address) => {
            windows::set_home(&app, &address);
            if !app.state::<Desk>().hidden.load(Ordering::SeqCst) {
                windows::show(&app, WebviewUrl::External(address));
            }
            if app.get_webview_window(quick::QUICK).is_some()
                || quick::is_wanted(&app)
                || chosen(&app, "prepare") == true
            {
                app.state::<Engine>().tell(json!({ "want": "ticket", "for": quick::QUICK }));
            }
        }
        Event::Ticket(address, to) if to == quick::QUICK => quick::open(&app, address),
        Event::Ticket(address, _) => windows::show(&app, WebviewUrl::External(address)),
        Event::Open(address) => outside::open(address.as_str()),
        Event::Notice { title, text } => tell_quietly(&app, title, text),
        Event::Choices(choices) => take(&app, choices),
        Event::Do(wish) => carry_out(&app, &wish),
        Event::InUse => windows::show(&app, WebviewUrl::App("in-use.html".into())),
        Event::NewerData => windows::show(&app, WebviewUrl::App("newer-data.html".into())),
        Event::Failed => windows::show(&app, WebviewUrl::App("failed.html".into())),
    });
}

/// Makes the desktop the way the person chose it, and tells the engine what became of it.
fn take(app: &AppHandle, choices: Value) {
    let desk = app.state::<Desk>();
    let before = std::mem::replace(&mut *desk.choices.lock().unwrap(), choices.clone());
    let same = |name: &str| !before.is_null() && before[name] == choices[name];
    let mut known = json!({});
    if !same("words") || !same("paused") {
        let shown = tray::update(app, &choices["words"], choices["paused"] == true);
        desk.choices.lock().unwrap()["tray"] = shown.into();
        known["tray"] = shown.into();
    } else {
        desk.choices.lock().unwrap()["tray"] = before["tray"].clone();
    }
    if !same("keys") {
        let keys = choices["keys"].as_str();
        known["shortcut"] = quick::listen(app, keys).into();
    }
    if !same("mode") && !(before.is_null() && choices["mode"] == "system") {
        windows::dress(app, &choices["mode"]);
    }
    if !same("zoom") && !(before.is_null() && choices["zoom"] == 100) {
        windows::enlarge(app);
    }
    if !same("start")
        && let Ok(program) = start::program(&app.env())
    {
        known["program"] = program.to_string_lossy().into();
        if !before.is_null() && choices["start"] == true {
            start::allow();
        }
        // Again at every start: the file may have been moved since.
        if let Err(error) = start::set(&program, choices["start"] == true) {
            eprintln!("starting together with the computer can't be changed: {error}");
            known["start"] = "failed".into();
        } else {
            known["start"] = "works".into();
        }
    }
    if !same("prepare") && !before.is_null() {
        if choices["prepare"] == true { quick::prepare(app) } else { quick::close(app) }
    }
    if before.is_null() && choices["updated"] == true {
        desk.hidden.store(false, Ordering::SeqCst); // whoever asked for the new version wants to see it
    }
    if known.as_object().is_some_and(|known| !known.is_empty()) {
        app.state::<Engine>().tell(json!({ "shell": known }));
    }
}

fn carry_out(app: &AppHandle, wish: &Value) {
    match wish["do"].as_str().unwrap_or_default() {
        "quit" => app.exit(0),
        "hide" => quick::hide(app),
        "size" => quick::resize(app, wish["height"].as_f64().unwrap_or_default()),
        "open" => {
            quick::hide(app);
            windows::forward(app, wish["to"].as_str(), None);
        }
        "look" => update::look(app),
        "install" => update::install(app),
        other => eprintln!("the engine wants something unknown: {other}"),
    }
}
