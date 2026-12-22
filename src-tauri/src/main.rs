//! The shell: the windows, the tray, the hotkey and the sidecar. Everything else lives in Python and TypeScript.

// Without this a release build opens a console window.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod sidecar;

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};

use serde::Serialize;
use tauri::image::Image;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Emitter, Manager, State, WebviewWindow, WebviewWindowBuilder, WindowEvent,
    include_image,
};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
use windows::Win32::UI::WindowsAndMessaging::SetForegroundWindow;

use sidecar::Api;

/// Reads the reward screen on request. The windows show this name to the player.
const HOTKEY: &str = "Ctrl+F8";
/// The event that tells the overlay page that the hotkey was pressed.
const READ_NOW: &str = "read-now";
/// The names of the windows in `tauri.conf.json`.
const MAIN: &str = "main";
const EDITOR: &str = "editor";
const HISTORY: &str = "history";
const OVERLAY: &str = "overlay";
/// The windows that the main window's buttons open and close.
const TOGGLED: [&str; 2] = [EDITOR, HISTORY];
/// The name of the tray icon, and what it says while all is well.
const TRAY: &str = "tray";
const TOOLTIP: &str = "FissureLens";
/// The tray icon with an amber dot, for when the player has to do something.
const ALERT_ICON: Image<'_> = include_image!("../assets/icon/tray-alert.png");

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

/// Name the event that tells the main window whether one of its windows is open.
fn shown_event(label: &str) -> String {
    format!("{label}-shown")
}

/// Open the editor or the history, or close it when it is already open. Both are made hidden with the other windows, so they open at once.
#[tauri::command]
fn toggle_window(app: AppHandle, label: &str) -> tauri::Result<()> {
    if !TOGGLED.contains(&label) {
        return Ok(());
    }
    let Some(window) = app.get_webview_window(label) else {
        return Ok(());
    };
    if window.is_visible()? && !window.is_minimized()? {
        return window.close();
    }
    bring_up(&window);
    app.emit_to(MAIN, &shown_event(label), true)
}

/// Mark the tray icon while the player has to do something, and say what. The main window decides that.
#[tauri::command]
fn set_alert(app: AppHandle, alert: Option<String>) -> tauri::Result<()> {
    let Some(tray) = app.tray_by_id(TRAY) else {
        return Ok(());
    };
    match alert {
        Some(text) => {
            tray.set_icon(Some(ALERT_ICON))?;
            tray.set_tooltip(Some(format!("{TOOLTIP}: {text}")))
        }
        None => {
            tray.set_icon(app.default_window_icon().cloned())?;
            tray.set_tooltip(Some(TOOLTIP))
        }
    }
}

/// Bring a window to the front, even from the tray. Tauri's own `set_focus` fakes an Alt key press when Windows says no, and the game would get it.
fn bring_up(window: &WebviewWindow) {
    let _ = window.show();
    let _ = window.unminimize();
    if let Ok(handle) = window.hwnd() {
        // When Windows says no, it blinks our taskbar button instead.
        let _ = unsafe { SetForegroundWindow(handle) };
    }
}

/// Close the editor and the history. Closing them also tells the main window's buttons.
fn close_toggled(app: &AppHandle) {
    for label in TOGGLED {
        if let Some(window) = app.get_webview_window(label) {
            let _ = window.close();
        }
    }
}

/// Bring the main window to the front.
fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        bring_up(&window);
    }
}

/// Add the tray icon. A click opens the main window, and the menu can also quit.
fn add_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let mut tray = TrayIconBuilder::with_id(TRAY)
        .tooltip(TOOLTIP)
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
        .plugin(tauri_plugin_dialog::init())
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
        .on_window_event(|window, event| match event {
            // Closing a window only hides it. The app stays in the tray, and the editor keeps its undo steps.
            WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                let _ = window.hide();
                if window.label() == MAIN {
                    close_toggled(window.app_handle());
                } else if TOGGLED.contains(&window.label()) {
                    let _ = window.emit_to(MAIN, &shown_event(window.label()), false);
                }
            }
            // Minimizing has no event of its own. It arrives as a new size, also when the taskbar did it.
            WindowEvent::Resized(_)
                if window.label() == MAIN && window.is_minimized().unwrap_or(false) =>
            {
                close_toggled(window.app_handle())
            }
            _ => {}
        })
        .invoke_handler(tauri::generate_handler![
            get_api,
            get_hotkey,
            has_given_up,
            toggle_window,
            set_alert
        ])
        .run(tauri::generate_context!())
        .expect("the app could not start");
}
