//! Starts the Python sidecar, and starts it again when it dies.
//!
//! The port and token stay the same for the whole run, so the windows simply connect again. Nothing here stops the sidecar. It watches our process id
//! and exits when we do, see `api/shutdown.py`.

use std::net::TcpListener;
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::{Command, ExitStatus};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;

/// The repository. The installed app will look next to itself instead, which comes with the installer.
const PROJECT: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/..");
/// A Windows flag that keeps Python from opening a console window.
const CREATE_NO_WINDOW: u32 = 0x0800_0000;
/// The first start and 3 restarts. Give up after that many within `RESTART_WINDOW`. `src/lib/health.ts` says "four times in a minute".
const MAX_STARTS: usize = 4;
const RESTART_WINDOW: Duration = Duration::from_secs(60);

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

/// Run the sidecar once and wait for it to end.
fn run(api: &Api) -> std::io::Result<ExitStatus> {
    let project = Path::new(PROJECT);
    Command::new(project.join(".venv/Scripts/python.exe"))
        .args(["-m", "api.main"])
        .current_dir(project)
        .env("FISSURELENS_PORT", api.port.to_string())
        .env("FISSURELENS_TOKEN", &api.token)
        .env("FISSURELENS_PARENT_PID", std::process::id().to_string())
        .creation_flags(CREATE_NO_WINDOW)
        .status()
}

/// Keep the sidecar running on a thread of its own, until it dies too often. Then `given_up` becomes true, so the windows can say so.
pub fn keep_running(api: Api, given_up: Arc<AtomicBool>) {
    thread::spawn(move || {
        let mut starts: Vec<Instant> = Vec::new();
        loop {
            starts.retain(|start| start.elapsed() < RESTART_WINDOW);
            if starts.len() == MAX_STARTS {
                eprintln!("The sidecar died {MAX_STARTS} times within a minute, giving up");
                given_up.store(true, Ordering::Relaxed);
                return;
            }
            starts.push(Instant::now());
            eprintln!("The sidecar ended: {:?}", run(&api));
        }
    });
}
