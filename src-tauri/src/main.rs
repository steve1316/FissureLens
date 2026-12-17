//! The shell: the windows, the tray, the hotkey and the sidecar. Everything else lives in Python and TypeScript.

// Without this a release build opens a console window.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod sidecar;

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use serde::Serialize;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, State, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};

use sidecar::Api;

/// Reads the reward screen on request. The windows show this name to the player.
const HOTKEY: &str = "Ctrl+F8";
/// The event that tells the overlay page that the hotkey was pressed.
const READ_NOW: &str = "read-now";
/// The names of the windows in `tauri.conf.json`.
const MAIN: &str = "main";
const OVERLAY: &str = "overlay";

/// Set when another program already uses the hotkey.
#[derive(Default)]
struct HotkeyTaken(AtomicBool);

/// Becomes true when the sidecar died too often and was not started again.
#[derive(Default)]
struct GivenUp(Arc<AtomicBool>);

/// The hotkey as the windows show it.
#[derive(Serialize)]
struct Hotkey {
    key: &'static str,
    works: bool,
}

/// Tell a window where the sidecar listens and which token it expects.
#[tauri::command]
fn get_api(api: State<'_, Api>) -> Api {
    api.inner().clone()
}

/// Tell a window which hotkey to press, and whether it works.
#[tauri::command]
fn get_hotkey(hotkey_taken: State<'_, HotkeyTaken>) -> Hotkey {
    Hotkey {
        key: HOTKEY,
        works: !hotkey_taken.0.load(Ordering::Relaxed),
    }
}

/// Tell a window without a connection whether it is worth waiting for the sidecar.
#[tauri::command]
fn has_given_up(given_up: State<'_, GivenUp>) -> bool {
    given_up.0.load(Ordering::Relaxed)
}

/// Bring the main window to the front.
fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

/// Add the tray icon. A click opens the main window, and the menu can also quit.
fn add_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let mut tray = TrayIconBuilder::new()
        .tooltip("FissureLens")
        .menu(&Menu::with_items(app, &[&open, &quit])?)
        .show_menu_on_left_click(false);
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.on_menu_event(|app, event| match event.id().as_ref() {
        "open" => show_main(app),
        "quit" => app.exit(0),
        _ => {}
    })
    .on_tray_icon_event(|tray, event| {
        if let TrayIconEvent::Click {
            button: MouseButton::Left,
            ..
        } = event
        {
            show_main(tray.app_handle());
        }
    })
    .build(app)?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        // This one has to come first. A second launch only brings up the first one's window.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            show_main(app)
        }))
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(HotkeyTaken::default())
        .setup(|app| {
            let api = Api::new()?;
            app.manage(api.clone());
            let given_up = GivenUp::default();
            sidecar::keep_running(api, given_up.0.clone());
            app.manage(given_up);

            add_tray(app.handle())?;
            let registered = app.global_shortcut().on_shortcut(HOTKEY, |app, _, event| {
                if event.state() == ShortcutState::Pressed {
                    let _ = app.emit_to(OVERLAY, READ_NOW, ());
                }
            });
            if let Err(error) = registered {
                eprintln!("{HOTKEY} could not be registered: {error}");
                app.state::<HotkeyTaken>().0.store(true, Ordering::Relaxed);
            }

            // These come last, and `create` is off in `tauri.conf.json`. Tauri would make them before all of this, and their pages ask only once.
            for config in &app.config().app.windows {
                let window = WebviewWindowBuilder::from_config(app.handle(), config)?.build()?;
                if config.label == OVERLAY {
                    window.set_ignore_cursor_events(true)?;
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the main window leaves the app in the tray.
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![get_api, get_hotkey, has_given_up])
        .run(tauri::generate_context!())
        .expect("the app could not start");
}
