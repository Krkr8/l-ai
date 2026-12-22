//! Starts the engine, listens to it, starts it again after a crash, and makes sure it never outlives the window.

use serde_json::Value;
use std::{
    io::{BufRead, BufReader, Write},
    path::Path,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, Url, path::BaseDirectory};

/// An engine that lived shorter than this before it crashed gets only a few more tries: it may crash every time.
const HEALTHY: Duration = Duration::from_secs(20);
/// How long to wait before each of these tries.
const TRIES: [Duration; 3] = [Duration::ZERO, Duration::from_millis(500), Duration::from_secs(2)];

pub enum Event {
    /// It answers now. The address lets one window in.
    Ready(Url),
    /// An address that lets another window in, and what that window is for.
    Ticket(Url, String),
    /// A page for the person's own browser, such as the one where they sign in to a connector.
    Open(Url),
    /// A message that came by itself, for a quiet word on the desktop.
    Notice {
        title: String,
        text: String,
    },
    /// What the person chose for the desktop, and the words for it. It comes again after every change.
    Choices(Value),
    /// Something the page wants from the desktop.
    Do(Value),
    InUse,
    /// A newer version has used this data, so this one must not touch it.
    NewerData,
    Failed,
}

#[derive(Default)]
struct Shared {
    child: Mutex<Option<Child>>,
    input: Mutex<Option<ChildStdin>>,
    ending: AtomicBool,
    /// It doesn't run, and nobody starts it again until the person asks for it.
    stopped: AtomicBool,
}

pub struct Engine(Arc<Shared>, thread::Thread);

impl Engine {
    pub fn start(app: &AppHandle, tell: impl Fn(Event) + Send + 'static) -> tauri::Result<Self> {
        let folder = app.path().resolve("engine", BaseDirectory::Resource)?;
        let shared = Arc::new(Shared::default());
        let ours = shared.clone();
        // Linux ends the engine when the *thread* that started it ends, so one thread keeps it for good.
        let keeper = thread::spawn(move || {
            let mut quick = 0;
            while !ours.ending.load(Ordering::SeqCst) {
                let started = Instant::now();
                let known = run_once(&folder, &ours, &tell).unwrap_or_else(|error| {
                    eprintln!("the engine didn't start: {error}");
                    false
                });
                if ours.ending.load(Ordering::SeqCst) {
                    break;
                }
                quick = if started.elapsed() < HEALTHY { quick + 1 } else { 1 };
                if let (false, Some(wait)) = (known, TRIES.get(quick - 1)) {
                    thread::sleep(*wait);
                    continue;
                }
                ours.stopped.store(true, Ordering::SeqCst);
                if !known {
                    tell(Event::Failed);
                }
                while ours.stopped.load(Ordering::SeqCst) {
                    thread::park();
                }
                quick = 0;
            }
            loop {
                thread::park();
            }
        });
        Ok(Self(shared, keeper.thread().clone()))
    }

    /// Starts it again, if it had stopped for good. False when it runs, or is about to.
    pub fn again(&self) -> bool {
        let stopped = self.0.stopped.swap(false, Ordering::SeqCst);
        if stopped {
            self.1.unpark();
        }
        stopped
    }

    /// Says something to the engine. What nobody hears while it starts again isn't important enough to be kept.
    pub fn tell(&self, message: Value) {
        if let Some(input) = &mut *self.0.input.lock().unwrap()
            && let Err(error) = writeln!(input, "{message}")
        {
            eprintln!("the engine can't hear: {error}");
        }
    }

    /// Asks the engine to end, and ends it if it doesn't.
    pub fn end(&self) {
        self.0.ending.store(true, Ordering::SeqCst);
        drop(self.0.input.lock().unwrap().take());
        let Some(mut child) = self.0.child.lock().unwrap().take() else { return };
        let until = Instant::now() + Duration::from_secs(4);
        while Instant::now() < until {
            if !matches!(child.try_wait(), Ok(None)) {
                return;
            }
            thread::sleep(Duration::from_millis(20));
        }
        kill(&mut child);
    }
}

/// Runs the engine until it ends. True when it explained why it can't run.
fn run_once(folder: &Path, shared: &Shared, tell: &impl Fn(Event)) -> std::io::Result<bool> {
    let python = folder.join(if cfg!(windows) { "python/python.exe" } else { "python/bin/python3.13" });
    let mut command = Command::new(python);
    command
        .args(["-I", "-B", "-X", "utf8", "-m", "l_ai", "--shell"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped());
    tie_to_us(&mut command);
    let mut child = command.spawn()?;
    end_with_us(&child)?;
    let output = child.stdout.take().expect("piped");
    *shared.input.lock().unwrap() = child.stdin.take();
    *shared.child.lock().unwrap() = Some(child);

    let mut explained = false;
    for line in BufReader::new(output).lines() {
        let Ok(message) = serde_json::from_str::<Value>(&line?) else { continue };
        if let Some(address) = message["ready"].as_str().and_then(|text| text.parse().ok()) {
            tell(Event::Ready(address));
        } else if let Some(address) = message["open"].as_str().and_then(|text| text.parse::<Url>().ok()) {
            if matches!(address.scheme(), "http" | "https") {
                tell(Event::Open(address));
            }
        } else if let (Some(title), Some(text)) =
            (message["notify"]["title"].as_str(), message["notify"]["text"].as_str())
        {
            tell(Event::Notice { title: title.to_owned(), text: text.to_owned() });
        } else if let (Some(address), Some(to)) =
            (message["ticket"].as_str().and_then(|text| text.parse().ok()), message["to"].as_str())
        {
            tell(Event::Ticket(address, to.to_owned()));
        } else if message["desktop"].is_object() {
            tell(Event::Choices(message["desktop"].clone()));
        } else if message["do"].is_string() {
            tell(Event::Do(message));
        } else if message["failed"] == "in-use" {
            explained = true;
            tell(Event::InUse);
        } else if message["failed"] == "newer-data" {
            explained = true;
            tell(Event::NewerData);
        }
    }
    // The output closed, so the engine is ending. [Engine::end] may have taken it already.
    if let Some(mut child) = shared.child.lock().unwrap().take() {
        child.wait()?;
    }
    Ok(explained)
}

/// The version of the engine that is installed now, which can be newer than the one that is running.
pub fn installed_version(app: &AppHandle) -> Option<String> {
    let path = app.path().resolve("engine/VERSION", BaseDirectory::Resource).ok()?;
    Some(std::fs::read_to_string(path).ok()?.trim().to_owned())
}

#[cfg(unix)]
fn tie_to_us(command: &mut Command) {
    use std::os::unix::process::CommandExt;
    command.process_group(0);
    #[cfg(target_os = "linux")]
    {
        let us = std::process::id();
        unsafe {
            command.pre_exec(move || {
                if libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL) != 0 {
                    return Err(std::io::Error::last_os_error());
                }
                // The parent may have ended just before the line above.
                if libc::getppid() as u32 != us {
                    return Err(std::io::Error::other("the window is gone"));
                }
                Ok(())
            });
        }
    }
}

#[cfg(unix)]
fn end_with_us(_: &Child) -> std::io::Result<()> {
    Ok(())
}

#[cfg(unix)]
fn kill(child: &mut Child) {
    unsafe { libc::kill(-(child.id() as i32), libc::SIGKILL) };
    let _ = child.wait();
}

#[cfg(windows)]
fn tie_to_us(command: &mut Command) {
    use std::os::windows::process::CommandExt;
    use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;
    command.creation_flags(CREATE_NO_WINDOW);
}

/// Puts the engine, and everything it starts, in a job that Windows closes when we end, even after a crash.
#[cfg(windows)]
fn end_with_us(child: &Child) -> std::io::Result<()> {
    use std::{mem, os::windows::io::AsRawHandle, ptr, sync::OnceLock};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation, SetInformationJobObject,
    };
    static JOB: OnceLock<usize> = OnceLock::new();
    let job = *JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(ptr::null(), ptr::null());
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = mem::zeroed();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ptr::from_ref(&limits).cast(),
            mem::size_of_val(&limits) as u32,
        );
        job as usize
    });
    if unsafe { AssignProcessToJobObject(job as _, child.as_raw_handle() as _) } == 0 {
        return Err(std::io::Error::last_os_error());
    }
    Ok(())
}

#[cfg(windows)]
fn kill(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}
