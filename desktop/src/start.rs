//! Starts L-Ai together with the computer, hidden, when the person wants that.

use std::{io, path::Path};

/// What is started: the AppImage file itself, not the folder it unpacks itself to.
pub fn program(env: &tauri::Env) -> io::Result<std::path::PathBuf> {
    tauri::process::current_binary(env)
}

#[cfg(target_os = "linux")]
pub fn set(program: &Path, on: bool) -> io::Result<()> {
    let config = std::env::var_os("XDG_CONFIG_HOME")
        .map(std::path::PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| Some(std::env::home_dir()?.join(".config")))
        .ok_or(io::ErrorKind::NotFound)?;
    let file = config.join("autostart/L-Ai.desktop");
    if !on {
        return match std::fs::remove_file(file) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => Err(error),
            _ => Ok(()),
        };
    }
    std::fs::create_dir_all(config.join("autostart"))?;
    let text = format!(
        "[Desktop Entry]\nType=Application\nName=L-Ai\nExec={} --hidden\nX-GNOME-Autostart-enabled=true\n",
        quoted(&program.to_string_lossy()),
    );
    if std::fs::read_to_string(&file).is_ok_and(|found| found == text) {
        return Ok(());
    }
    std::fs::write(file, text)
}

/// A path the way a desktop file wants it.
#[cfg(target_os = "linux")]
fn quoted(path: &str) -> String {
    let mut text = String::from("\"");
    for letter in path.chars() {
        match letter {
            '"' | '`' | '$' => text.push_str("\\\\"),
            '\\' => text.push_str("\\\\\\"),
            '%' => text.push('%'),
            _ => {}
        }
        text.push(letter);
    }
    text + "\""
}

#[cfg(windows)]
pub fn set(program: &Path, on: bool) -> io::Result<()> {
    use windows_sys::Win32::{
        Foundation::{ERROR_FILE_NOT_FOUND, ERROR_SUCCESS},
        System::Registry::{HKEY_CURRENT_USER, REG_SZ, RegDeleteKeyValueW, RegSetKeyValueW},
    };
    const PLACE: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
    let wide = |text: &str| text.encode_utf16().chain([0]).collect::<Vec<u16>>();
    let (place, name) = (wide(PLACE), wide("L-Ai"));
    let told = if on {
        let value = wide(&format!("\"{}\" --hidden", program.display()));
        let size = (value.len() * 2) as u32;
        unsafe {
            RegSetKeyValueW(
                HKEY_CURRENT_USER,
                place.as_ptr(),
                name.as_ptr(),
                REG_SZ,
                value.as_ptr().cast(),
                size,
            )
        }
    } else {
        unsafe { RegDeleteKeyValueW(HKEY_CURRENT_USER, place.as_ptr(), name.as_ptr()) }
    };
    match told {
        ERROR_SUCCESS | ERROR_FILE_NOT_FOUND => Ok(()),
        other => Err(io::Error::from_raw_os_error(other as i32)),
    }
}

/// Switched on here again after it was switched off in the Task Manager, which keeps a note of that.
#[cfg(windows)]
pub fn allow() {
    use windows_sys::Win32::System::Registry::{HKEY_CURRENT_USER, RegDeleteKeyValueW};
    let wide = |text: &str| text.encode_utf16().chain([0]).collect::<Vec<u16>>();
    let place = wide(r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run");
    unsafe { RegDeleteKeyValueW(HKEY_CURRENT_USER, place.as_ptr(), wide("L-Ai").as_ptr()) };
}

#[cfg(not(windows))]
pub fn allow() {}

#[cfg(not(any(target_os = "linux", windows)))]
pub fn set(_: &Path, _: bool) -> io::Result<()> {
    Err(io::ErrorKind::Unsupported.into())
}

#[cfg(all(test, target_os = "linux"))]
mod tests {
    #[test]
    fn odd_folders_stay_one_word() {
        assert_eq!(super::quoted("/home/kim/My Apps/L-Ai.AppImage"), "\"/home/kim/My Apps/L-Ai.AppImage\"");
        assert_eq!(super::quoted("/a$b/100%/\"c\""), "\"/a\\\\$b/100%%/\\\\\"c\\\\\"\"");
    }
}
