//! Brings a page back when the process that draws it has crashed. By itself its window would stay empty for good, also
//! after it was closed and opened again.

use crate::{engine::Engine, quick::QUICK, windows::MAIN};
use serde_json::json;
use std::{
    collections::{HashMap, HashSet},
    sync::Mutex,
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, WebviewWindow, WindowEvent};

/// A page that crashes again and again gets no more tries than this by itself, until the person opens its window.
const TRIES: usize = 3;
const WITHIN: Duration = Duration::from_secs(60);
/// One crash is told several times when a page had more than one process.
const ONE_CRASH: Duration = Duration::from_secs(1);

#[derive(Default)]
pub struct Mending {
    crashed: Mutex<HashMap<String, Vec<Instant>>>,
    /// The windows that are empty, and get their page when they are wanted.
    empty: Mutex<HashSet<String>>,
}

/// Has to be called for every window when it is made.
pub fn watch(window: &WebviewWindow) {
    let (app, name) = (window.app_handle().clone(), window.label().to_owned());
    let watched = window.with_webview(move |view| listen(&view, move |all| crashed(&app, &name, all)));
    if let Err(error) = watched {
        eprintln!("a crash of the page won't be noticed: {error}");
    }
}

/// Calls [then] when the process of the page has ended, with `true` when nothing at all is left of the web view.
#[cfg(target_os = "linux")]
fn listen(view: &tauri::webview::PlatformWebview, then: impl Fn(bool) + Send + 'static) {
    use webkit2gtk::WebViewExt;
    view.inner().connect_web_process_terminated(move |_, why| {
        eprintln!("the process of the page has ended: {why:?}");
        then(false);
    });
}

#[cfg(windows)]
fn listen(view: &tauri::webview::PlatformWebview, then: impl Fn(bool) + Send + 'static) {
    use webview2_com::{Microsoft::Web::WebView2::Win32::*, ProcessFailedEventHandler};
    let handler = ProcessFailedEventHandler::create(Box::new(move |_, what| {
        let mut kind = COREWEBVIEW2_PROCESS_FAILED_KIND::default();
        if let Some(what) = what {
            unsafe { what.ProcessFailedKind(&mut kind)? };
        }
        eprintln!("a process of the page has ended: {kind:?}");
        // The others, such as the one for the graphics card, come back by themselves.
        match kind {
            COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED => then(true),
            COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED => then(false),
            _ => {}
        }
        Ok(())
    }));
    let listening =
        unsafe { view.controller().CoreWebView2().and_then(|web| web.add_ProcessFailed(&handler, &mut 0)) };
    if let Err(error) = listening {
        eprintln!("a crash of the page won't be noticed: {error}");
    }
}

fn crashed(app: &AppHandle, name: &str, all: bool) {
    let (app, name) = (app.clone(), name.to_owned());
    // Not from within: the web view is still busy with its end.
    thread::spawn(move || {
        let _ = app.clone().run_on_main_thread(move || mend(&app, &name, all));
    });
}

fn mend(app: &AppHandle, name: &str, all: bool) {
    let Some(window) = app.get_webview_window(name) else { return };
    let state = app.state::<Mending>();
    let may_try =
        is_worth_a_try(state.crashed.lock().unwrap().entry(name.to_owned()).or_default(), Instant::now());
    // A main window that is closed gets its page when it is opened: a new window would show itself. The quick box stays
    // hidden, and has to be ready before it is wanted.
    let seen = name == QUICK || window.is_visible().unwrap_or(false);
    let fill_now = may_try && seen;
    if !all {
        state.empty.lock().unwrap().insert(name.to_owned());
        if fill_now {
            fill(app, name);
        }
        return;
    }
    state.empty.lock().unwrap().remove(name);
    // Where a window is missing, the next wish for it opens a new one. It is gone only a moment later: a page that came
    // before that would still go to the old one, and be lost with it.
    let (app, name) = (app.clone(), name.to_owned());
    window.on_window_event(move |event| {
        if fill_now && matches!(event, WindowEvent::Destroyed) {
            fill(&app, &name);
        }
    });
    let _ = window.destroy();
}

fn is_worth_a_try(before: &mut Vec<Instant>, now: Instant) -> bool {
    before.retain(|then| now.duration_since(*then) < WITHIN);
    if before.last().is_none_or(|last| now.duration_since(*last) >= ONE_CRASH) {
        before.push(now);
    }
    before.len() <= TRIES
}

/// Gives an empty window its page again. Says whether it was empty.
pub fn fill_if_empty(app: &AppHandle, name: &str) -> bool {
    let empty = app.state::<Mending>().empty.lock().unwrap().contains(name);
    if empty {
        fill(app, name);
    }
    empty
}

fn fill(app: &AppHandle, name: &str) {
    app.state::<Mending>().empty.lock().unwrap().remove(name);
    let window = app.get_webview_window(name);
    let own = window.filter(|one| name == MAIN && one.url().is_ok_and(|at| crate::windows::is_own_page(&at)));
    match own {
        // One of the small pages, which are there when the engine isn't.
        Some(window) => {
            let _ = window.reload();
        }
        // The engine opens its page once more, at the same place. What was being typed is remembered there.
        None => app.state::<Engine>().tell(json!({ "want": "ticket", "for": name })),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_page_that_always_crashes_is_left_alone_after_a_while() {
        let (mut before, start) = (Vec::new(), Instant::now());
        let after = |seconds| start + Duration::from_secs(seconds);
        assert!([0, 2, 4].map(|at| is_worth_a_try(&mut before, after(at))).iter().all(|worth| *worth));
        assert!(!is_worth_a_try(&mut before, after(6)));
        assert!(is_worth_a_try(&mut before, after(90)));
    }

    #[test]
    fn a_crash_that_is_told_more_than_once_counts_once() {
        let (mut before, start) = (Vec::new(), Instant::now());
        let after = |ms| start + Duration::from_millis(ms);
        assert!(
            [0, 10, 20, 30, 40].map(|at| is_worth_a_try(&mut before, after(at))).iter().all(|worth| *worth)
        );
        assert_eq!(before.len(), 1);
        // One that crashes at once, every time, doesn't go on for ever either.
        assert!((1..20).map(|at| is_worth_a_try(&mut before, after(at * 300))).any(|worth| !worth));
    }
}
