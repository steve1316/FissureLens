//! Starts the Python sidecar, and starts it again when it dies.
//!
//! The port and token stay the same for the whole run, so the windows simply connect again. Nothing here stops the sidecar. It watches our process id
//! and exits when we do, see `api/shutdown.py`.

use std::net::TcpListener;
use std::os::windows::process::CommandExt;
use std::process::Command;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;

/// The repository. Only a build without the `packed` feature runs from it.
#[cfg(not(feature = "packed"))]
const PROJECT: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/..");
/// A Windows flag that keeps Python from opening a console window.
const CREATE_NO_WINDOW: u32 = 0x0800_0000;
/// The first start and 3 restarts. Give up after that many within `RESTART_WINDOW`. `src/lib/health.ts` says "four times in a minute".
/// It is also how often in a row a blocked start is tried, however long each one takes.
const MAX_STARTS: usize = 4;
const RESTART_WINDOW: Duration = Duration::from_secs(60);
/// How long to wait after a blocked start. Whatever blocked a file may be done by then.
const BLOCKED_PAUSE: Duration = Duration::from_secs(2);

/// What the sidecar is doing, for windows without a connection. The names are values of `Stage` in `src/lib/api.ts`.
pub type Stage = Arc<Mutex<&'static str>>;
/// The exe is still unpacking it, which can take a while on a slow disk.
const UNPACKING: &str = "unpacking";
/// It was started. Whether it answers yet is for the windows to find out.
const STARTED: &str = "started";
/// It died too often and is not started again.
const GONE: &str = "gone";
/// It could not be unpacked or started, and is not tried again.
const BLOCKED: &str = "blocked";

/// Where the sidecar listens, and the secret it expects.
#[derive(Clone, Serialize)]
pub struct Api {
    port: u16,
    token: String,
}

impl Api {
    /// Pick a free port and make up a token of 32 random bytes.
    pub fn new() -> Result<Self, Box<dyn std::error::Error>> {
        let port = TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port();
        let mut bytes = [0u8; 32];
        getrandom::fill(&mut bytes)?;
        Ok(Self {
            port,
            token: bytes.iter().map(|byte| format!("{byte:02x}")).collect(),
        })
    }
}

/// Prepare the sidecar that is inside the exe.
#[cfg(feature = "packed")]
fn find_program() -> std::io::Result<Command> {
    crate::engine::unpack().map(Command::new)
}

/// Unpack everything again at the next start of the app, because one of the files may be missing or broken.
#[cfg(feature = "packed")]
fn distrust_files() {
    if let Err(error) = crate::engine::distrust() {
        eprintln!("The unpacked files could not be marked: {error}");
    }
}

/// Do nothing, because the repository has no unpacked files.
#[cfg(not(feature = "packed"))]
fn distrust_files() {}

/// Prepare the sidecar from the repository.
#[cfg(not(feature = "packed"))]
fn find_program() -> std::io::Result<Command> {
    let project = std::path::Path::new(PROJECT);
    let mut command = Command::new(project.join(".venv/Scripts/python.exe"));
    command.args(["-m", "api.main"]).current_dir(project);
    Ok(command)
}

/// Run the sidecar once and wait for it to end. An error means that it never ran.
fn run(api: &Api, stage: &Stage) -> std::io::Result<()> {
    *stage.lock().unwrap() = UNPACKING;
    let mut command = find_program()?;
    let mut sidecar = command
        .env("FISSURELENS_PORT", api.port.to_string())
        .env("FISSURELENS_TOKEN", &api.token)
        .env("FISSURELENS_PARENT_PID", std::process::id().to_string())
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()?;
    *stage.lock().unwrap() = STARTED;
    eprintln!("The sidecar ended: {:?}", sidecar.wait());
    Ok(())
}

/// Keep the sidecar running on a thread of its own, until it dies or gets blocked too often. Returns what it is doing, which goes on changing.
pub fn keep_running(api: Api) -> Stage {
    let shared = Stage::new(Mutex::new(UNPACKING));
    let stage = shared.clone();
    thread::spawn(move || {
        let mut starts: Vec<Instant> = Vec::new();
        let mut blocked = 0;
        let ending = loop {
            let start = Instant::now();
            if let Err(error) = run(&api, &stage) {
                eprintln!("The sidecar could not be started: {error}");
                blocked += 1;
                if blocked == MAX_STARTS {
                    break BLOCKED;
                }
                thread::sleep(BLOCKED_PAUSE);
                continue;
            }
            blocked = 0;
            starts.push(start);
            starts.retain(|start| start.elapsed() < RESTART_WINDOW);
            if starts.len() == MAX_STARTS {
                break GONE;
            }
        };
        eprintln!("Giving up on the sidecar: {ending}");
        distrust_files();
        *stage.lock().unwrap() = ending;
    });
    shared
}
