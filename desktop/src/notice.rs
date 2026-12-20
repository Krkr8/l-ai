//! A quiet word on the desktop. `clicked` gets what Wayland wants to see before a window may come forward.

#[cfg(target_os = "linux")]
pub fn show(_: String, title: String, text: String, clicked: impl Fn(Option<String>) + Send + 'static) {
    // It stays until somebody looks at it, and so does the thread.
    std::thread::spawn(move || {
        if let Err(error) = linux::show(&title, &text, clicked) {
            eprintln!("nothing could be said on the desktop: {error}");
        }
    });
}

#[cfg(target_os = "linux")]
mod linux {
    use std::collections::HashMap;
    use zbus::{
        blocking::{Connection, Proxy},
        zvariant::Value,
    };

    const PLACE: &str = "org.freedesktop.Notifications";
    const GONE: u32 = 0;

    pub fn show(title: &str, text: &str, clicked: impl Fn(Option<String>)) -> zbus::Result<()> {
        let desktop = Proxy::new(&Connection::session()?, PLACE, "/org/freedesktop/Notifications", PLACE)?;
        let can: Vec<String> = desktop.call("GetCapabilities", &())?;
        let text = if can.iter().any(|one| one == "body-markup") { plain(text) } else { text.to_owned() };
        let signals = desktop.receive_all_signals()?; // before it is shown, so that none is missed
        let hints =
            HashMap::from([("suppress-sound", Value::from(true)), ("desktop-entry", Value::from("L-Ai"))]);
        let icon = match std::env::var("APPDIR") {
            Ok(inside) => format!("{inside}/usr/share/icons/hicolor/128x128/apps/l-ai.png"),
            Err(_) => "l-ai".to_owned(),
        };
        let actions = ["default", title];
        let ours: u32 = desktop.call(
            "Notify",
            &("L-Ai", GONE, icon.as_str(), title, text.as_str(), &actions[..], hints, -1i32),
        )?;
        let mut token = None;
        for signal in signals {
            let header = signal.header();
            match header.member().map(|name| name.as_str()) {
                Some("ActivationToken") => {
                    let (id, given): (u32, String) = signal.body().deserialize()?;
                    if id == ours {
                        token = Some(given);
                    }
                }
                Some("ActionInvoked") => {
                    let (id, _): (u32, String) = signal.body().deserialize()?;
                    if id == ours {
                        clicked(token.take());
                    }
                }
                Some("NotificationClosed") => {
                    let (id, _): (u32, u32) = signal.body().deserialize()?;
                    if id == ours {
                        break;
                    }
                }
                _ => {}
            }
        }
        Ok(())
    }

    /// Some desktops read the text as markup.
    pub fn plain(text: &str) -> String {
        text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
    }

    #[cfg(test)]
    mod tests {
        #[test]
        fn a_title_is_never_markup() {
            assert_eq!(super::plain("a <b>&\"c"), "a &lt;b&gt;&amp;\"c");
        }
    }
}

#[cfg(windows)]
pub fn show(id: String, title: String, text: String, clicked: impl Fn(Option<String>) + Send + 'static) {
    use tauri_winrt_notification::Toast;
    let toast = Toast::new(&id).title(&title).text1(&text).sound(None).on_activated(move |_| {
        clicked(None);
        Ok(())
    });
    if let Err(error) = toast.show() {
        eprintln!("nothing could be said on the desktop: {error}");
    }
}

#[cfg(not(any(target_os = "linux", windows)))]
pub fn show(_: String, _: String, _: String, _: impl Fn(Option<String>) + Send + 'static) {}
