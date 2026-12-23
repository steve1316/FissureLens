//! Starting with Windows. The registry is the only place that knows about it, so nothing of ours can disagree with it.

use serde::Serialize;
use windows_registry::{CURRENT_USER, Result};

/// What Windows starts when this user signs in.
const RUN: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
/// What the player turned off in Task Manager. The entry in `RUN` stays there then.
const APPROVED: &str = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";
/// Our name in both. A development build has its own, so that it never replaces the player's.
const NAME: &str = if cfg!(feature = "packed") {
    "FissureLens"
} else {
    "FissureLens dev"
};
/// What Windows adds when it should start us minimized.
pub const MINIMIZED: &str = "--minimized";

/// How we start with Windows.
#[derive(Serialize)]
pub struct Startup {
    /// Whether Windows starts us.
    on: bool,
    /// Whether that is minimized. This is the usual way, so it is also the answer while there is no entry.
    minimized: bool,
}

/// Tell how we start with Windows.
#[tauri::command]
pub fn get_startup() -> Startup {
    let entry = read_entry();
    Startup {
        on: entry.is_some() && !is_blocked(),
        minimized: entry.is_none_or(|command| command.ends_with(MINIMIZED)),
    }
}

/// Change how we start with Windows, and tell how it is now. That is the old state when Windows says no.
#[tauri::command]
pub fn set_startup(on: bool, minimized: bool) -> Startup {
    let changed = if on { turn_on(minimized) } else { turn_off() };
    if let Err(error) = changed {
        eprintln!("Starting with Windows could not be changed: {error}");
    }
    get_startup()
}

/// Follow the exe when the player has moved or renamed it.
#[cfg(feature = "packed")]
pub fn refresh() {
    let Some(entry) = read_entry() else {
        return;
    };
    if let Err(error) = write_entry(entry.ends_with(MINIMIZED)) {
        eprintln!("Starting with Windows could not follow the exe: {error}");
    }
}

/// Read the command that Windows starts, if there is one.
fn read_entry() -> Option<String> {
    CURRENT_USER.open(RUN).ok()?.get_string(NAME).ok()
}

/// Tell whether the player turned us off in Task Manager. The first byte of its value is odd then.
fn is_blocked() -> bool {
    CURRENT_USER
        .open(APPROVED)
        .and_then(|key| key.get_value(NAME))
        .is_ok_and(|value| value.first().is_some_and(|byte| byte % 2 == 1))
}

/// Make Windows start us, also when Task Manager was told not to.
fn turn_on(minimized: bool) -> Result<()> {
    write_entry(minimized)?;
    if is_blocked() {
        CURRENT_USER
            .options()
            .write()
            .open(APPROVED)?
            .remove_value(NAME)?;
    }
    Ok(())
}

/// Remove our entry.
fn turn_off() -> Result<()> {
    if read_entry().is_none() {
        return Ok(());
    }
    CURRENT_USER.options().write().open(RUN)?.remove_value(NAME)
}

/// Write the command that starts this exe.
fn write_entry(minimized: bool) -> Result<()> {
    let exe = std::env::current_exe()?;
    CURRENT_USER
        .create(RUN)?
        .set_string(NAME, make_command(&exe.to_string_lossy(), minimized))
}

/// Make the command for an exe. Its path can have spaces, so it needs quotes.
fn make_command(exe: &str, minimized: bool) -> String {
    let extra = if minimized {
        format!(" {MINIMIZED}")
    } else {
        String::new()
    };
    format!("\"{exe}\"{extra}")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_command_has_quotes_and_the_switch() {
        let exe = r"C:\My Tools\FissureLens.exe";
        assert_eq!(make_command(exe, false), r#""C:\My Tools\FissureLens.exe""#);
        assert_eq!(
            make_command(exe, true),
            r#""C:\My Tools\FissureLens.exe" --minimized"#
        );
    }
}
