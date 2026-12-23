//! Updates of the app itself. The exe replaces itself, so there is no installer and nobody is asked for administrator rights.
//!
//! The pages decide when each step runs, because they know whether a reward screen is open. See `src/lib/update.ts`.

use std::ffi::OsString;
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::time::Duration;

use serde::Serialize;
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_updater::{Update, UpdaterExt};
use tokio::task::AbortHandle;
use windows::Win32::Foundation::CloseHandle;
use windows::Win32::System::Threading::{OpenProcess, PROCESS_SYNCHRONIZE, WaitForSingleObject};

/// The switch that a new version gets from the old one, with the old one's process id behind it.
const AFTER: &str = "--after-update";
/// How long a new version waits for the old one to end, in milliseconds.
const END_TIME: u32 = 30_000;
/// How long the server may say nothing before we give up.
const SILENCE: Duration = Duration::from_secs(30);
/// What the exe is called for a moment while it gets replaced. Both go behind its whole name.
const OLD: &str = ".old";
const NEW: &str = ".new";

/// Why a step did not work. The names are values of `Trouble` in `src/lib/update.ts`.
#[derive(Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Trouble {
    /// The exe's folder cannot be written to.
    Folder,
    /// Anything else, such as no connection or a wrong signature.
    Other,
}

/// A newer version, for the pages.
#[derive(Serialize)]
pub struct Found {
    /// Such as `1.1.0`.
    version: String,
    /// The release's changelog.
    notes: String,
}

/// The newer version, once there is one.
#[derive(Default)]
pub struct Updates {
    /// Where to get it.
    found: Mutex<Option<Update>>,
    /// Whether the new exe lies next to ours, complete and with a good signature.
    ready: AtomicBool,
    /// The check or the download.
    request: Mutex<Request>,
}

/// The one request that can run at a time.
#[derive(Default)]
struct Request {
    /// Whether a reward screen is open. Nothing starts then.
    held: bool,
    /// Stops the request that is running.
    running: Option<AbortHandle>,
}

impl Updates {
    /// Run a request, in the place of any other. Returns nothing when it was stopped or not even started.
    async fn run<T: Send + 'static>(
        &self,
        work: impl Future<Output = T> + Send + 'static,
    ) -> Option<T> {
        let task = {
            let mut request = self.request.lock().unwrap();
            if request.held {
                return None;
            }
            let task = tauri::async_runtime::spawn(work);
            if let Some(other) = request.running.replace(task.inner().abort_handle()) {
                other.abort();
            }
            task
        };
        task.await.ok()
    }

    /// Stop the request that is running and let no other one start, or allow them again.
    fn hold(&self, on: bool) {
        let mut request = self.request.lock().unwrap();
        request.held = on;
        if on && let Some(running) = request.running.take() {
            running.abort();
        }
    }
}

/// Write down what went wrong.
fn report(error: impl std::fmt::Display) -> Trouble {
    eprintln!("The update did not work: {error}");
    Trouble::Other
}

/// Look for a newer version. There is never one for `yarn start`, because it has no exe to replace.
#[tauri::command]
pub async fn check_update(
    app: AppHandle,
    updates: State<'_, Updates>,
) -> Result<Option<Found>, Trouble> {
    if cfg!(not(feature = "packed")) {
        return Ok(None);
    }
    let agent = format!(
        "FissureLens/{} (+https://github.com/steve1316/FissureLens)",
        app.package_info().version
    );
    let updater = app
        .updater_builder()
        .configure_client(move |client| client.user_agent(&agent).read_timeout(SILENCE))
        .build()
        .map_err(report)?;
    let answer = updates.run(async move { updater.check().await }).await;
    let found = answer.ok_or(Trouble::Other)?.map_err(report)?;
    let shown = found.as_ref().map(|update| Found {
        version: update.version.clone(),
        notes: update.body.clone().unwrap_or_default(),
    });
    let before = std::mem::replace(&mut *updates.found.lock().unwrap(), found.clone());
    // A download that could not be installed stays good for another try, until there is something newer.
    if before.map(|update| update.version) != found.map(|update| update.version) {
        updates.ready.store(false, SeqCst);
    }
    Ok(shown)
}

/// Download the newer version, check its signature and put it next to our exe. Returns false when it was stopped.
#[tauri::command]
pub async fn download_update(
    updates: State<'_, Updates>,
    progress: Channel<u8>,
) -> Result<bool, Trouble> {
    if updates.ready.load(SeqCst) {
        return Ok(true);
    }
    let exe = std::env::current_exe().map_err(report)?;
    // Asked first, so nobody waits for a download that has no place to go.
    try_folder(&exe)?;
    let Some(update) = updates.found.lock().unwrap().clone() else {
        return Err(report("there is no newer version"));
    };
    let (mut have, mut told) = (0, 0);
    let count = move |length: usize, total: Option<u64>| {
        have += length as u64;
        let percent = total.map_or(0, |total| (have * 100 / total.max(1)).min(100) as u8);
        if percent != told {
            told = percent;
            let _ = progress.send(percent);
        }
    };
    let Some(answer) = updates
        .run(async move { update.download(count, || {}).await })
        .await
    else {
        return Ok(false);
    };
    write_new(&exe, &answer.map_err(report)?).map_err(report)?;
    updates.ready.store(true, SeqCst);
    Ok(true)
}

/// Stop everything while a reward screen is open, and allow it again afterwards.
#[tauri::command]
pub fn hold_updates(updates: State<'_, Updates>, on: bool) {
    updates.hold(on);
}

/// Put the new version in the place of this one, start it and end the app. When this fails, everything is as it was. Returns false when a reward
/// screen is open.
#[tauri::command]
pub async fn install_update(app: AppHandle, updates: State<'_, Updates>) -> Result<bool, Trouble> {
    if updates.request.lock().unwrap().held {
        return Ok(false);
    }
    let exe = std::env::current_exe().map_err(report)?;
    // Taken, so a second call never swaps the exe again.
    if !updates.ready.swap(false, SeqCst) {
        return Err(report("nothing was downloaded"));
    }
    if let Err(error) = swap(&exe).and_then(|()| start(&app, &exe)) {
        updates.ready.store(beside(&exe, NEW).exists(), SeqCst);
        return Err(report(error));
    }
    crate::quit(&app);
    Ok(true)
}

/// Delete what the last update left next to the exe. The pages ask for it once this version's sidecar answers.
#[tauri::command]
pub fn clean_update() {
    if cfg!(not(feature = "packed")) {
        return;
    }
    if let Ok(exe) = std::env::current_exe() {
        let _ = fs::remove_file(beside(&exe, OLD));
        let _ = fs::remove_file(beside(&exe, NEW));
    }
}

/// Wait for the old version to end, when it has just started this one. Without that, this one would only bring up the old one's window.
pub fn wait_for_old() {
    let mut args = std::env::args().skip_while(|arg| arg != AFTER).skip(1);
    let Some(id) = args.next().and_then(|id| id.parse().ok()) else {
        return;
    };
    // SAFETY: the handle is ours and gets closed. An error means that the old version is gone already.
    unsafe {
        if let Ok(old) = OpenProcess(PROCESS_SYNCHRONIZE, false, id) {
            WaitForSingleObject(old, END_TIME);
            let _ = CloseHandle(old);
        }
    }
}

/// Whether the player has the main window open. The new version only shows itself then, so it never opens over the game.
fn is_open(app: &AppHandle) -> bool {
    app.get_webview_window(crate::MAIN)
        .is_some_and(|window| crate::is_shown(&window))
}

/// Get the path of a file next to the exe, such as `FissureLens.exe.old`.
fn beside(exe: &Path, ending: &str) -> PathBuf {
    let mut path = OsString::from(exe);
    path.push(ending);
    path.into()
}

/// Find out whether the exe's folder can be written to.
fn try_folder(exe: &Path) -> Result<(), Trouble> {
    let new = beside(exe, NEW);
    File::create(&new)
        .and_then(|_| fs::remove_file(&new))
        .map_err(|error| {
            report(error);
            Trouble::Folder
        })
}

/// Write the new exe next to ours.
fn write_new(exe: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let mut file = File::create(beside(exe, NEW))?;
    file.write_all(bytes)?;
    file.sync_all()
}

/// Swap our exe for the new one. Windows lets a running exe get another name, but not get deleted or written to.
fn swap(exe: &Path) -> std::io::Result<()> {
    let old = beside(exe, OLD);
    fs::rename(exe, &old)?;
    fs::rename(beside(exe, NEW), exe).or_else(|error| fs::rename(&old, exe).and(Err(error)))
}

/// Undo the swap. The new exe stays next to ours for another try.
fn swap_back(exe: &Path) -> std::io::Result<()> {
    // Our own exe matters more, and it can also take the name while the new one has it.
    let _ = fs::rename(exe, beside(exe, NEW));
    fs::rename(beside(exe, OLD), exe)
}

/// Start the new version, or undo the swap when Windows does not let it start.
fn start(app: &AppHandle, exe: &Path) -> std::io::Result<()> {
    let mut command = Command::new(exe);
    command.args([AFTER, &std::process::id().to_string()]);
    if !is_open(app) {
        command.arg(crate::startup::MINIMIZED);
    }
    command
        .spawn()
        .map(drop)
        .or_else(|error| swap_back(exe).and(Err(error)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use tauri::async_runtime::block_on;

    /// Make an empty folder with an exe that says `one` in it.
    fn make_exe(name: &str) -> PathBuf {
        let folder =
            std::env::temp_dir().join(format!("fissurelens-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        fs::create_dir_all(&folder).unwrap();
        let exe = folder.join("My tool.exe");
        fs::write(&exe, "one").unwrap();
        exe
    }

    #[test]
    fn the_new_exe_takes_the_old_ones_name_and_can_be_swapped_back() {
        let exe = make_exe("swap");
        // Left over from an update before this one.
        fs::write(beside(&exe, OLD), "zero").unwrap();
        write_new(&exe, b"two").unwrap();
        swap(&exe).unwrap();
        assert_eq!(fs::read(&exe).unwrap(), b"two");
        assert_eq!(fs::read(beside(&exe, OLD)).unwrap(), b"one");
        swap_back(&exe).unwrap();
        assert_eq!(fs::read(&exe).unwrap(), b"one");
        assert_eq!(fs::read(beside(&exe, NEW)).unwrap(), b"two");
        fs::remove_dir_all(exe.parent().unwrap()).unwrap();
    }

    #[test]
    fn an_exe_that_cannot_be_swapped_stays() {
        // The new one is gone, so only the second step fails.
        let exe = make_exe("gone");
        assert!(swap(&exe).is_err());
        assert_eq!(fs::read(&exe).unwrap(), b"one");
        // A folder has the name that the old one would get, so the first step fails.
        write_new(&exe, b"two").unwrap();
        fs::create_dir(beside(&exe, OLD)).unwrap();
        assert!(swap(&exe).is_err());
        assert_eq!(fs::read(&exe).unwrap(), b"one");
        fs::remove_dir_all(exe.parent().unwrap()).unwrap();
    }

    #[test]
    fn a_reward_screen_stops_requests_and_lets_none_start() {
        let updates = Arc::new(Updates::default());
        let run = |updates: Arc<Updates>| async move { updates.run(async { 1 }).await };
        assert_eq!(block_on(run(updates.clone())), Some(1));
        // This request would never end by itself.
        let (tell, started) = std::sync::mpsc::channel();
        let endless = tauri::async_runtime::spawn({
            let updates = updates.clone();
            async move {
                let work = async move {
                    tell.send(()).unwrap();
                    std::future::pending::<()>().await
                };
                updates.run(work).await
            }
        });
        started.recv().unwrap();
        updates.hold(true);
        assert_eq!(block_on(endless).unwrap(), None);
        assert_eq!(block_on(run(updates.clone())), None);
        updates.hold(false);
        assert_eq!(block_on(run(updates)), Some(1));
    }
}
