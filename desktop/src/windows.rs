//! The main window: how it opens, comes forward, and remembers its size and place.

use crate::{engine::Engine, outside};
use serde_json::{Value, json};
use std::sync::{
    Mutex,
    atomic::{AtomicBool, Ordering},
};
use tauri::{
    AppHandle, LogicalSize, Manager, PhysicalPosition, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
    WindowEvent,
    webview::{NewWindowResponse, PageLoadEvent},
};

pub const MAIN: &str = "main";

#[derive(Default)]
pub struct Desk {
    /// Where the engine answers right now. No window may show anything else.
    home: Mutex<Option<Url>>,
    /// What the person chose, as the engine says it.
    pub choices: Mutex<Value>,
    /// Where the main window is, and what the engine knows of that.
    place: Mutex<(Option<Place>, Option<Place>)>,
    /// Where to go in the window that is about to open.
    wanted: Mutex<Option<String>>,
    /// It isn't shown before the person wants it.
    pub hidden: AtomicBool,
}

/// In the units of the screen, except for the size, which is the same on every screen.
#[derive(Clone, Copy, PartialEq, Debug)]
struct Place {
    x: i32,
    y: i32,
    width: f64,
    height: f64,
    full: bool,
}

impl Place {
    fn read(value: &Value) -> Option<Self> {
        let number = |name: &str| value[name].as_f64().filter(|number| number.abs() < 100_000.0);
        Some(Self {
            x: number("x")? as i32,
            y: number("y")? as i32,
            width: number("width")?.max(360.0),
            height: number("height")?.max(480.0),
            full: value["full"].as_bool()?,
        })
    }

    fn write(self) -> Value {
        json!({ "x": self.x, "y": self.y, "width": self.width, "height": self.height, "full": self.full })
    }

    /// Whether enough of its upper edge is on a screen to take hold of it. Screens come and go.
    fn can_be_reached(&self, screens: &[(PhysicalPosition<i32>, tauri::PhysicalSize<u32>)]) -> bool {
        screens.iter().any(|(at, size)| {
            let right = at.x + size.width as i32;
            let below = at.y + size.height as i32;
            self.x + 100 <= right
                && self.x + self.width as i32 >= at.x + 100
                && self.y >= at.y - 10
                && self.y + 40 <= below
        })
    }
}

pub fn set_home(app: &AppHandle, home: &Url) {
    *app.state::<Desk>().home.lock().unwrap() = Some(home.clone());
}

pub fn chosen(app: &AppHandle, name: &str) -> Value {
    app.state::<Desk>().choices.lock().unwrap()[name].clone()
}

pub fn word(app: &AppHandle, name: &str) -> String {
    chosen(app, "words")[name].as_str().unwrap_or_default().to_owned()
}

/// What every window of L-Ai has to keep to: it shows only our own page, and links open in the person's browser.
pub fn guarded<'a>(
    app: &AppHandle,
    builder: WebviewWindowBuilder<'a, tauri::Wry, AppHandle>,
) -> WebviewWindowBuilder<'a, tauri::Wry, AppHandle> {
    let app = app.clone();
    builder
        .on_navigation(move |url| is_ours(url, app.state::<Desk>().home.lock().unwrap().as_ref()))
        .on_new_window(|url, _| {
            if matches!(url.scheme(), "http" | "https" | "mailto") {
                outside::open(url.as_str());
            }
            NewWindowResponse::Deny
        })
}

/// Brings the main window to the front, at [to] if that is given.
pub fn forward(app: &AppHandle, to: Option<&str>, token: Option<String>) {
    let Some(window) = app.get_webview_window(MAIN) else {
        let desk = app.state::<Desk>();
        desk.hidden.store(false, Ordering::SeqCst);
        *desk.wanted.lock().unwrap() = to.map(str::to_owned);
        app.state::<Engine>().tell(json!({ "want": "ticket", "for": MAIN }));
        return;
    };
    if let Some(to) = to {
        let _ = window.eval(format!("location.hash = {}", json!(to)));
    }
    permit(&window, token);
    let _ = window.unminimize();
    let _ = window.show();
    let _ = window.set_focus();
}

/// Wayland lets a window come forward only with a token from the place where the person clicked.
#[cfg(target_os = "linux")]
pub fn permit(window: &WebviewWindow, token: Option<String>) {
    use gtk::{glib, prelude::*};
    let Some(token) = token.and_then(|token| std::ffi::CString::new(token).ok()) else { return };
    let app = window.app_handle();
    // GTK's own function for this, `set_startup_id`, does nothing on Wayland.
    let _ = app.run_on_main_thread(move || {
        let Some(display) = gtk::gdk::Display::default() else { return };
        if display.type_().name() == "GdkWaylandDisplay" {
            let display: *mut gtk::gdk::ffi::GdkDisplay =
                glib::translate::ToGlibPtr::to_glib_none(&display).0;
            unsafe {
                gdk_wayland_sys::gdk_wayland_display_set_startup_notification_id(
                    display.cast(),
                    token.as_ptr(),
                );
            }
        }
    });
}

#[cfg(not(target_os = "linux"))]
pub fn permit(_: &WebviewWindow, _: Option<String>) {}

pub fn show(app: &AppHandle, target: WebviewUrl) {
    let desk = app.state::<Desk>();
    let target = match (target, desk.wanted.lock().unwrap().take()) {
        (WebviewUrl::External(mut address), Some(to)) => {
            address.set_fragment(Some(to.trim_start_matches('#')));
            WebviewUrl::External(address)
        }
        (target, _) => target,
    };
    if let Some(window) = app.get_webview_window(MAIN) {
        // The engine was started again: the page signs in with its new ticket.
        if let WebviewUrl::External(address) = target {
            let _ = window.navigate(address);
        }
        return;
    }
    let place = Place::read(&chosen(app, "place"));
    let size =
        place.map_or(LogicalSize::new(1180.0, 800.0), |place| LogicalSize::new(place.width, place.height));
    let builder = WebviewWindowBuilder::new(app, MAIN, target)
        .title("L-Ai")
        .inner_size(size.width, size.height)
        .min_inner_size(360.0, 480.0)
        .center()
        .visible(false)
        .disable_drag_drop_handler() // files are dropped on the page itself
        .on_page_load(|window, load| {
            if load.event() == PageLoadEvent::Finished {
                let _ = window.show();
            }
        });
    let window = match guarded(app, builder).build() {
        Ok(window) => window,
        Err(error) => {
            eprintln!("the window didn't open: {error}");
            app.exit(1);
            return;
        }
    };
    if let Some(place) = place {
        let screens: Vec<_> = window
            .available_monitors()
            .unwrap_or_default()
            .iter()
            .map(|one| (*one.position(), *one.size()))
            .collect();
        if place.can_be_reached(&screens) {
            let _ = window.set_position(PhysicalPosition::new(place.x, place.y));
        }
        if place.full {
            let _ = window.maximize();
        }
        *desk.place.lock().unwrap() = (Some(place), Some(place));
    }
    let app = app.clone();
    let ours = window.clone();
    window.on_window_event(move |event| match event {
        WindowEvent::Resized(_) | WindowEvent::Moved(_) => watch(&app, &ours),
        WindowEvent::Focused(false) => remember(&app),
        WindowEvent::CloseRequested { api, .. } => {
            remember(&app);
            if chosen(&app, "keep") == true {
                api.prevent_close();
                let _ = ours.hide();
                crate::say_that_it_stays(&app);
            } else {
                app.exit(0);
            }
        }
        _ => {}
    });
}

fn watch(app: &AppHandle, window: &WebviewWindow) {
    if window.is_minimized().unwrap_or(false) || !window.is_visible().unwrap_or(false) {
        return;
    }
    let full = window.is_maximized().unwrap_or(false) || window.is_fullscreen().unwrap_or(false);
    let (Ok(at), Ok(size), Ok(scale)) = (window.outer_position(), window.inner_size(), window.scale_factor())
    else {
        return;
    };
    let size = size.to_logical::<f64>(scale);
    let desk = app.state::<Desk>();
    let place = &mut desk.place.lock().unwrap().0;
    match place {
        Some(before) if full => before.full = true, // and the size it goes back to stays as it was
        _ => *place = Some(Place { x: at.x, y: at.y, width: size.width, height: size.height, full }),
    }
}

/// Tells the engine where the window is now, for the next start.
pub fn remember(app: &AppHandle) {
    let desk = app.state::<Desk>();
    let mut place = desk.place.lock().unwrap();
    if let (Some(now), told) = *place
        && told != Some(now)
    {
        place.1 = Some(now);
        app.state::<Engine>().tell(json!({ "shell": { "place": now.write() } }));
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
    use tauri::PhysicalSize;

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

    #[test]
    fn a_window_never_opens_where_no_screen_is() {
        let place = |x, y| Place { x, y, width: 1180.0, height: 800.0, full: false };
        let one = [(PhysicalPosition::new(0, 0), PhysicalSize::new(1920, 1080))];
        let two = [one[0], (PhysicalPosition::new(1920, 0), PhysicalSize::new(2560, 1440))];
        assert!(place(100, 100).can_be_reached(&one));
        assert!(place(-200, 0).can_be_reached(&one));
        assert!(place(2500, 300).can_be_reached(&two));
        assert!(!place(2500, 300).can_be_reached(&one)); // the second screen was unplugged
        assert!(!place(100, -700).can_be_reached(&one));
        assert!(!place(-1150, 10).can_be_reached(&one));
    }

    #[test]
    fn a_place_survives_being_written_down() {
        let place = Place { x: -8, y: 3, width: 900.5, height: 700.0, full: true };
        assert_eq!(Place::read(&place.write()), Some(place));
        assert_eq!(Place::read(&json!({ "x": 1e99, "y": 0, "width": 1, "height": 1, "full": false })), None);
        assert_eq!(Place::read(&Value::Null), None);
    }
}
