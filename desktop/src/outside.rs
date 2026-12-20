//! Opens pages in the person's own browser.

use std::ffi::OsString;
#[cfg(target_os = "linux")]
use std::{os::unix::process::CommandExt, process::Stdio, thread};

#[cfg(target_os = "linux")]
pub fn open(address: &str) {
    let commands = open::commands(address);
    let known = match std::env::var("APPDIR") {
        Ok(inside) if !inside.is_empty() => Some(without(&inside, std::env::vars_os())),
        _ => None,
    };
    // It can run for as long as the browser does.
    thread::spawn(move || {
        for mut command in commands {
            if let Some(known) = &known {
                command.env_clear().envs(known.iter().cloned());
            }
            command.process_group(0).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
            if command.status().is_ok_and(|status| status.success()) {
                return;
            }
        }
        eprintln!("no browser could be opened");
    });
}

#[cfg(not(target_os = "linux"))]
pub fn open(address: &str) {
    if let Err(error) = open::that_detached(address) {
        eprintln!("no browser could be opened: {error}");
    }
}

/// An AppImage puts its own folders everywhere, and a browser that finds its libraries there doesn't start.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn without(inside: &str, known: impl Iterator<Item = (OsString, OsString)>) -> Vec<(OsString, OsString)> {
    known
        .filter_map(|(name, value)| {
            let Some(text) = value.to_str() else { return Some((name, value)) };
            if !text.split(':').any(|part| part.starts_with(inside)) {
                return Some((name, value));
            }
            let others: Vec<_> =
                text.split(':').filter(|part| !part.is_empty() && !part.starts_with(inside)).collect();
            (!others.is_empty()).then(|| (name, others.join(":").into()))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_browser_gets_nothing_from_inside_the_package() {
        let known = [
            ("PATH", "/tmp/image/usr/bin/:/usr/local/bin:/usr/bin"),
            ("LD_LIBRARY_PATH", "/tmp/image/usr/lib/:/tmp/image/lib/:"),
            ("GTK_PATH", "/tmp/image/usr/lib/gtk-3.0"),
            ("APPDIR", "/tmp/image"),
            ("LANG", "C.UTF-8"),
            ("EMPTY", ""),
            ("WITH_GAP", "/opt/lib::/usr/lib"),
        ];
        let found = without("/tmp/image", known.map(|(name, value)| (name.into(), value.into())).into_iter());
        let wanted = [
            ("PATH", "/usr/local/bin:/usr/bin"),
            ("LANG", "C.UTF-8"),
            ("EMPTY", ""),
            ("WITH_GAP", "/opt/lib::/usr/lib"),
        ];
        assert_eq!(found, wanted.map(|(name, value)| (name.into(), value.into())));
    }
}
