//! The shell: the windows, the tray, the hotkey and the sidecar. Everything else lives in Python and TypeScript.

// Without this a release build opens a console window.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(feature = "packed")]
mod engine;
mod sidecar;
mod startup;
mod update;

use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::time::Duration;

use serde::Serialize;
use tauri::image::Image;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Emitter, Manager, State, WebviewWindow, WebviewWindowBuilder, Window, WindowEvent,
    include_image,
};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
use windows::Win32::Foundation::CloseHandle;
use windows::Win32::System::Threading::{
    OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION, QueryFullProcessImageNameW,
};
use windows::Win32::UI::Shell::ShellExecuteW;
use windows::Win32::UI::WindowsAndMessaging::{
    GetForegroundWindow, GetWindowTextW, GetWindowThreadProcessId, IDYES, MB_ICONWARNING, MB_YESNO,
    MessageBoxW, SW_SHOWMINNOACTIVE, SW_SHOWNORMAL, SetForegroundWindow, ShowWindow,
};
use windows::core::{PCWSTR, PWSTR, w};

use sidecar::{Api, Stage};

/// The event that tells the overlay page that the hotkey was pressed.
const READ_NOW: &str = "read-now";
/// The event that tells every window which hotkey there is now.
const HOTKEY_CHANGED: &str = "hotkey-changed";
/// The game's program. `api/capture/window.py` looks for the same one.
const GAME_EXE: &str = "warframe.x64.exe";
/// Only the rehearsal sets this. It names the window to use in place of the game's.
const GAME_TITLE: &str = "FISSURELENS_GAME_TITLE";
/// How often we look whether the game is in front.
const FRONT_TIME: Duration = Duration::from_millis(250);
/// Enough for any path or title that we compare.
const MAX_TEXT: usize = 1024;
/// The event that tells every window to save what is not saved yet, and how long they have for it.
const QUITTING: &str = "quitting";
const QUIT_TIME: Duration = Duration::from_millis(500);
/// The names of the windows in `tauri.conf.json`.
const MAIN: &str = "main";
const EDITOR: &str = "editor";
const HISTORY: &str = "history";
const SETUP: &str = "setup";
const SETTINGS: &str = "settings";
const NEWS: &str = "news";
const OVERLAY: &str = "overlay";
/// The windows that the main window's buttons open and close.
const TOGGLED: [&str; 5] = [EDITOR, HISTORY, SETUP, SETTINGS, NEWS];
/// The name of the tray icon, and what it says while all is well.
const TRAY: &str = "tray";
const TOOLTIP: &str = "FissureLens";
/// The tray icon with an amber dot, for when the player has to do something.
const ALERT_ICON: Image<'_> = include_image!("../assets/icon/tray-alert.png");
/// The amber dot alone, for the corner of the taskbar button.
const BADGE: Image<'_> = include_image!("../assets/icon/badge.png");
/// How long Windows needs to make the taskbar button of a window that shows. Before that, it forgets the dot.
const BUTTON_TIME: Duration = Duration::from_millis(500);

/// The hotkey as the windows show it.
#[derive(Clone, Serialize)]
struct Hotkey {
    /// Its name, such as `Ctrl+F8`.
    key: String,
    /// Whether it is ours. It is not when another program uses it.
    works: bool,
}

/// What we have to remember about the hotkey. Only the main thread changes it.
#[derive(Default)]
struct WantedHotkey {
    /// The one that the player wants. There is none until the main window has read the settings.
    current: Mutex<Option<Hotkey>>,
    /// Whether the game was in front when the key was last turned on or off.
    in_game: AtomicBool,
}

/// What we have to remember about the main window.
#[derive(Default)]
struct MainWindow {
    /// Whether it hides in the tray when it is minimized.
    to_tray: AtomicBool,
    /// Whether its taskbar button has the amber dot.
    alert: AtomicBool,
    /// Whether it is on the taskbar while Tauri still thinks that it is hidden.
    unnoticed: AtomicBool,
}

/// Tell a window where the sidecar listens and which token it expects.
#[tauri::command]
fn get_api(api: State<'_, Api>) -> Api {
    api.inner().clone()
}

/// Tell a window which hotkey to press, and whether it works.
#[tauri::command]
fn get_hotkey(wanted: State<'_, WantedHotkey>) -> Option<Hotkey> {
    wanted.current.lock().unwrap().clone()
}

/// Make another key read the screen, and return whether it is ours. Without a key, the current one is off briefly while the player picks another.
#[tauri::command]
fn set_hotkey(
    app: AppHandle,
    wanted: State<'_, WantedHotkey>,
    key: Option<String>,
) -> tauri::Result<bool> {
    release_hotkey(&app);
    let Some(key) = key else {
        return Ok(false);
    };
    // Outside the game this only tries the key, to learn whether another program has it.
    let works = register_hotkey(&app, &key);
    let in_game = game_in_front();
    if !in_game {
        release_hotkey(&app);
    }
    wanted.in_game.store(in_game, SeqCst);
    let mut current = wanted.current.lock().unwrap();
    // A new key that is taken replaces nothing. The player then tries another one, or keeps the old one.
    if works || current.as_ref().is_none_or(|old| old.key == key) {
        let hotkey = Hotkey { key, works };
        app.emit(HOTKEY_CHANGED, &hotkey)?;
        *current = Some(hotkey);
    }
    Ok(works)
}

/// Take a key for ourselves, and return whether Windows let us. No other program gets it until we release it.
fn register_hotkey(app: &AppHandle, key: &str) -> bool {
    let registered = app.global_shortcut().on_shortcut(key, |app, _, event| {
        // The player can leave the game just before the key is released.
        if event.state() == ShortcutState::Pressed && game_in_front() {
            let _ = app.emit_to(OVERLAY, READ_NOW, ());
        }
    });
    if let Err(error) = &registered {
        eprintln!("{key} could not be registered: {error}");
    }
    registered.is_ok()
}

/// Give the key back to the other programs.
fn release_hotkey(app: &AppHandle) {
    if let Err(error) = app.global_shortcut().unregister_all() {
        eprintln!("The hotkey could not be turned off: {error}");
    }
}

/// Keep the hotkey only while the game is in front, so that it types as usual everywhere else.
fn watch_front(app: AppHandle) {
    std::thread::spawn(move || {
        loop {
            std::thread::sleep(FRONT_TIME);
            if game_in_front() == app.state::<WantedHotkey>().in_game.load(SeqCst) {
                continue;
            }
            let handle = app.clone();
            // `set_hotkey` runs there too, so the two never get in each other's way.
            if app
                .run_on_main_thread(move || follow_front(&handle))
                .is_err()
            {
                return;
            }
        }
    });
}

/// Turn the hotkey on when the game came to the front, and off when it left. The windows only hear of it when another program took the key meanwhile,
/// or gave it back.
fn follow_front(app: &AppHandle) {
    let wanted = app.state::<WantedHotkey>();
    let in_game = game_in_front();
    wanted.in_game.store(in_game, SeqCst);
    release_hotkey(app);
    if !in_game {
        return;
    }
    if let Some(hotkey) = wanted.current.lock().unwrap().as_mut() {
        let works = register_hotkey(app, &hotkey.key);
        if works != hotkey.works {
            hotkey.works = works;
            let _ = app.emit(HOTKEY_CHANGED, &*hotkey);
        }
    }
}

/// Check whether the player is in the game. Only the front window's title or its program's name is read.
fn game_in_front() -> bool {
    let mut text = [0; MAX_TEXT];
    // SAFETY: this only asks. There may be no such window, and then the calls below find nothing.
    let window = unsafe { GetForegroundWindow() };
    if let Some(title) = std::env::var(GAME_TITLE).ok().filter(|it| !it.is_empty()) {
        // SAFETY: Windows gets the buffer with its size.
        let size = unsafe { GetWindowTextW(window, &mut text) };
        return String::from_utf16_lossy(&text[..size as usize]) == title;
    }
    let (mut id, mut size) = (0, MAX_TEXT as u32);
    // SAFETY: the buffer is as large as `size` says, and the handle is closed right after its only use.
    let named = unsafe {
        GetWindowThreadProcessId(window, Some(&mut id));
        let Ok(process) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, id) else {
            return false;
        };
        let named = QueryFullProcessImageNameW(
            process,
            PROCESS_NAME_WIN32,
            PWSTR(text.as_mut_ptr()),
            &mut size,
        );
        let _ = CloseHandle(process);
        named
    };
    named.is_ok()
        && Path::new(&String::from_utf16_lossy(&text[..size as usize]))
            .file_name()
            .is_some_and(|name| name.eq_ignore_ascii_case(GAME_EXE))
}

/// Tell a window without a connection what the sidecar is doing, and so whether it is worth waiting for.
#[tauri::command]
fn get_stage(stage: State<'_, Stage>) -> &'static str {
    *stage.lock().unwrap()
}

/// Name the event that tells whether a window is open. The main window's buttons and the window itself listen to it.
fn shown_event(label: &str) -> String {
    format!("{label}-shown")
}

/// Find one of the windows that the main window opens.
fn find_toggled(app: &AppHandle, label: &str) -> Option<WebviewWindow> {
    TOGGLED
        .contains(&label)
        .then(|| app.get_webview_window(label))?
}

/// Open one of the main window's windows, or bring it to the front. All are made hidden when the app starts, so they open at once.
#[tauri::command]
fn open_window(app: AppHandle, label: &str) -> tauri::Result<()> {
    let Some(window) = find_toggled(&app, label) else {
        return Ok(());
    };
    bring_up(&window);
    app.emit(&shown_event(label), true)
}

/// Open one of the main window's windows, or close it when it is already open.
#[tauri::command]
fn toggle_window(app: AppHandle, label: &str) -> tauri::Result<()> {
    match find_toggled(&app, label) {
        Some(window) if is_shown(&window) => window.close(),
        _ => open_window(app, label),
    }
}

/// Show the main window for the first time, once its page knows how large it is. The page knows the last choice, because the settings come later.
#[tauri::command]
fn show_first(app: AppHandle, main: State<'_, MainWindow>, tray: bool) {
    main.to_tray.store(tray, SeqCst);
    if std::env::args().any(|arg| arg == startup::MINIMIZED) {
        if !tray {
            show_minimized(&app);
        }
    } else if let Some(window) = app.get_webview_window(MAIN) {
        // Showing it also brings it to the front.
        let _ = window.show();
        mark_button_soon(&app);
    }
}

/// Choose whether the main window hides in the tray when it is minimized. The page says so whenever the settings arrive.
#[tauri::command]
fn set_minimize_to(main: State<'_, MainWindow>, tray: bool) {
    main.to_tray.store(tray, SeqCst);
}

/// Open the folder with everything that we keep on this PC.
#[tauri::command]
fn open_data_folder() -> tauri::Result<()> {
    Command::new("explorer").arg(data_dir()?).spawn()?;
    Ok(())
}

/// Mark the tray icon and the taskbar button while the player has to do something, and say what. The main window decides that.
#[tauri::command]
fn set_alert(
    app: AppHandle,
    main: State<'_, MainWindow>,
    alert: Option<String>,
) -> tauri::Result<()> {
    main.alert.store(alert.is_some(), SeqCst);
    mark_button(&app);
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

/// Put the main window on the taskbar without opening it.
fn show_minimized(app: &AppHandle) {
    let Some(window) = app.get_webview_window(MAIN) else {
        return;
    };
    // The player may have opened it from the tray in the meantime.
    if window.is_visible().unwrap_or(true) {
        return;
    }
    if let Ok(hwnd) = window.hwnd() {
        // Tauri can only do this by making the window active first, which would take the keyboard from another program.
        let _ = unsafe { ShowWindow(hwnd, SW_SHOWMINNOACTIVE) };
        app.state::<MainWindow>().unnoticed.store(true, SeqCst);
        mark_button_soon(app);
    }
}

/// Put the amber dot on the main window's taskbar button, or take it off.
fn mark_button(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN) {
        let alert = app.state::<MainWindow>().alert.load(SeqCst);
        let _ = window.set_overlay_icon(alert.then_some(BADGE));
    }
}

/// Do the same after the window was hidden, because its taskbar button is a new one then.
fn mark_button_soon(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(BUTTON_TIME);
        mark_button(&app);
    });
}

/// Whether the player can see a window, at least behind others.
fn is_shown(window: &WebviewWindow) -> bool {
    window.is_visible().unwrap_or(false) && !window.is_minimized().unwrap_or(false)
}

/// Hide a window. Tauri may not have noticed that it is minimized, and would then break it for good.
fn hide(window: &Window) {
    if window.is_minimized().unwrap_or(false) {
        let _ = window.minimize();
    }
    let _ = window.hide();
}

/// End the app. The windows go at once, and their pages get a moment to save what the player did last.
fn quit(app: &AppHandle) {
    static QUITS: AtomicBool = AtomicBool::new(false);
    if QUITS.swap(true, SeqCst) {
        return;
    }
    close_toggled(app);
    for window in app.webview_windows().into_values() {
        hide(&window.as_ref().window());
    }
    let _ = app.emit(QUITTING, ());
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(QUIT_TIME);
        app.exit(0);
    });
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

/// Close every window but the main one. Closing them also tells the main window's buttons.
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
        mark_button_soon(app);
    }
}

/// Add the tray icon. A click opens the main window, and the menu can also quit.
fn add_tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let mut tray = TrayIconBuilder::with_id(TRAY)
        .tooltip(TOOLTIP)
        .menu(&Menu::with_items(app, &[&open, &quit_item])?)
        .show_menu_on_left_click(false);
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.on_menu_event(|app, event| match event.id().as_ref() {
        "open" => show_main(app),
        "quit" => quit(app),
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

/// Find the folder for everything that we keep on this PC. `api/store/db.py` uses the same one.
fn data_dir() -> std::io::Result<PathBuf> {
    std::env::var_os("LOCALAPPDATA")
        .map(|local| PathBuf::from(local).join("FissureLens"))
        .ok_or_else(|| std::io::Error::other("LOCALAPPDATA is not set"))
}

/// Open our page on GitHub in the browser.
#[tauri::command]
fn open_page() {
    open_url(w!("https://github.com/steve1316/FissureLens"));
}

/// Open an address in the browser.
fn open_url(url: PCWSTR) {
    // SAFETY: the address is a constant, and no window has to own this.
    unsafe { ShellExecuteW(None, w!("open"), url, None, None, SW_SHOWNORMAL) };
}

/// Offer Microsoft's download of WebView2, which draws our windows. Windows 11 has it, and some older Windows 10 PCs do not.
fn offer_webview() {
    // SAFETY: the texts are constants, and there is no window yet that could own these.
    let answer = unsafe {
        MessageBoxW(
            None,
            w!(
                "FissureLens needs Microsoft Edge WebView2, and this PC does not have it.\n\nOpen Microsoft's download page? Install it, then start FissureLens again."
            ),
            w!("FissureLens"),
            MB_YESNO | MB_ICONWARNING,
        )
    };
    if answer == IDYES {
        open_url(w!(
            "https://developer.microsoft.com/microsoft-edge/webview2/#download"
        ));
    }
}

fn main() {
    update::wait_for_old();
    if tauri::webview_version().is_err() {
        return offer_webview();
    }
    tauri::Builder::default()
        // This one has to come first. A second launch only brings up the first one's window.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            show_main(app)
        }))
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(WantedHotkey::default())
        .manage(MainWindow::default())
        .manage(update::Updates::default())
        .setup(|app| {
            let api = Api::new()?;
            app.manage(api.clone());
            app.manage(sidecar::keep_running(api));

            add_tray(app.handle())?;
            watch_front(app.handle().clone());
            #[cfg(feature = "packed")]
            startup::refresh();

            // These come last, and `create` is off in `tauri.conf.json`. Tauri would make them before all of this, and their pages ask only once.
            let web = data_dir()?.join("web");
            for config in &app.config().app.windows {
                let window = WebviewWindowBuilder::from_config(app.handle(), config)?
                    .data_directory(web.clone())
                    .build()?;
                if config.label == OVERLAY {
                    window.set_ignore_cursor_events(true)?;
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            // Closing the main window ends the app. The others only hide, so the editor keeps its undo steps.
            WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                if window.label() == MAIN {
                    return quit(window.app_handle());
                }
                hide(window);
                if TOGGLED.contains(&window.label()) {
                    let _ = window.emit(&shown_event(window.label()), false);
                }
            }
            // Minimizing has no event of its own. It arrives as a new size, also when the taskbar did it.
            WindowEvent::Resized(_) if window.label() == MAIN => {
                let main = window.state::<MainWindow>();
                if !window.is_minimized().unwrap_or(false) {
                    if main.unnoticed.swap(false, SeqCst) {
                        let _ = window.show();
                    }
                    return;
                }
                close_toggled(window.app_handle());
                if main.to_tray.load(SeqCst) {
                    hide(window);
                }
            }
            _ => {}
        })
        .invoke_handler(tauri::generate_handler![
            get_api,
            get_hotkey,
            set_hotkey,
            get_stage,
            open_window,
            toggle_window,
            show_first,
            set_minimize_to,
            open_data_folder,
            open_page,
            set_alert,
            startup::get_startup,
            startup::set_startup,
            update::check_update,
            update::download_update,
            update::hold_updates,
            update::install_update,
            update::clean_update
        ])
        .run(tauri::generate_context!())
        .expect("the app could not start");
}
