use std::path::{Path, PathBuf};
#[cfg(any(not(windows), test))]
use std::{collections::HashMap, fs};
#[cfg(not(windows))]
use std::{io::{Read, Write}, net::{SocketAddr, TcpStream}, time::Duration};

use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, State, Theme, Url, WebviewUrl,
    WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
#[cfg(any(target_os = "macos", windows))]
use tauri::menu::{Menu, MenuEvent, MenuItem};
use tauri_plugin_global_shortcut::{
    Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutEvent, ShortcutState,
};

#[cfg(windows)]
mod windows_backend;
#[cfg(not(windows))]
mod backend_log;
#[cfg(not(windows))]
mod backend_sidecar;
#[cfg(target_os = "macos")]
mod sticker_link;
#[cfg(target_os = "macos")]
mod sticker_reply;
#[cfg(target_os="macos")]
mod sticker_voice;
#[cfg_attr(not(any(windows, test)), allow(dead_code))]
mod sticker_model;
#[cfg(windows)]
mod sticker_pending;
#[cfg(windows)]
mod sticker_win;
#[cfg(windows)]
mod sticker_win32;

#[cfg(not(windows))]
const BACKEND_URL: &str = "http://127.0.0.1:8791/cockpit.html";
#[cfg(not(windows))]
const FALLBACK_URL: &str = "tauri://localhost/index.html";
#[cfg(any(not(windows), test))]
const CONFIG_RELATIVE_PATH: &str = ".orrery/config.json";

struct HotkeyBinding(String);

#[cfg(any(windows, test))]
fn wsl_script_for_bash(script: &str) -> String {
    script.replace('\r', "")
}

// Ordered fallbacks keep ORRERY usable when a resident macOS utility owns the
// preferred binding. Change this list to customize the application hotkey.
#[cfg(not(windows))]
fn hotkey_candidates() -> [(&'static str, Shortcut); 4] {
    [
        (
            "Cmd+Shift+O",
            Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::KeyO),
        ),
        (
            "Cmd+Ctrl+O",
            Shortcut::new(Some(Modifiers::SUPER | Modifiers::CONTROL), Code::KeyO),
        ),
        (
            "Cmd+Alt+O",
            Shortcut::new(Some(Modifiers::SUPER | Modifiers::ALT), Code::KeyO),
        ),
        (
            "Cmd+Shift+F19",
            Shortcut::new(Some(Modifiers::SUPER | Modifiers::SHIFT), Code::F19),
        ),
    ]
}

#[cfg(windows)]
fn hotkey_candidates() -> [(&'static str, Shortcut); 3] {
    [
        (
            "Ctrl+Shift+O",
            Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyO),
        ),
        (
            "Ctrl+Alt+O",
            Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyO),
        ),
        (
            "Ctrl+Shift+F19",
            Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::F19),
        ),
    ]
}

#[cfg(not(windows))]
const INHERITED_SESSION_ENV: [&str; 12] = [
    "TMUX", "TMUX_PANE", "LC_ALL", "AGENT_NAME", "CLAUDECODE",
    "MCP_AGENT_MAIL_TOKEN", "CHILD_REGISTRATION_TOKEN", "PARENT_AGENT",
    "PROJECT_KEY", "PYTHONPATH", "VIRTUAL_ENV", "CODEX_HOME",
];
#[cfg(not(windows))]
const SESSION_MARKER_ENV: [&str; 3] = ["AGENT_NAME", "CLAUDECODE", "TMUX"];
#[cfg(not(windows))]
const SESSION_CONDITIONAL_ENV: [&str; 8] = [
    "AGENTSTACK_RUNTIME_MODE", "AGENTSTACK_FRESH_CLIENT_CONTEXT",
    "ORRERY_FRESH_MAIL_INSTANCE_ID", "AGENTSTACK_CLIENT_CONFIG",
    "AGENTSTACK_GLOBAL_SERVER_CONFIG", "AGENTSTACK_PROJECT_KEY", "TMUX_TMPDIR",
    "AGENTSTACK_HOME",
];

// A terminal or an agent session must not decide how the cockpit starts. The
// inherited runtime/project context, install home, and tmux temp directory are
// only dropped when one of the markers above is present: doing so
// unconditionally would override a saved ~/.orrery/config.json,
// ~/.agentstack/env.sh, or explicit setting.
#[cfg(not(windows))]
fn inherited_session_removals(session_marker: bool) -> Vec<&'static str> {
    let mut keys = INHERITED_SESSION_ENV.to_vec();
    if session_marker {
        keys.extend(SESSION_CONDITIONAL_ENV);
    }
    keys
}

// A Codex child's private home is temporary. A user's own CODEX_HOME is a real
// setting, so only the two layouts the launcher creates are treated as
// inherited: child-agents/<name>.codex-home and clients/<id>/providers/codex.
#[cfg(not(windows))]
fn is_child_codex_home(value: Option<&std::ffi::OsStr>) -> bool {
    let Some(value) = value else { return false };
    let text = value.to_string_lossy();
    (text.ends_with(".codex-home") && text.rsplit('/').nth(1) == Some("child-agents"))
        || (text.ends_with("/providers/codex") && text.rsplit('/').nth(3) == Some("clients"))
}

#[cfg(not(windows))]
fn clean_inherited_env(command: &mut std::process::Command) {
    let session_marker = SESSION_MARKER_ENV
        .iter()
        .any(|key| std::env::var_os(key).is_some());
    for key in inherited_session_removals(session_marker) {
        if key == "CODEX_HOME" && !is_child_codex_home(std::env::var_os(key).as_deref()) {
            continue;
        }
        command.env_remove(key);
    }
}

#[cfg(not(windows))]
fn startup_plan() -> Result<serde_json::Value, String> {
    let (python, script) = backend_sidecar_paths()?;
    let loader = script.parent().ok_or("FRESH_STARTUP_UNAVAILABLE")?.join("runtime_target.py");
    let mut command = std::process::Command::new(python);
    command.arg(loader).arg("--startup-json");
    clean_inherited_env(&mut command);
    let output = command.output()
        .map_err(|_| "FRESH_STARTUP_UNAVAILABLE".to_owned())?;
    if !output.status.success() || output.stdout.len() > 65536 {
        return Err("FRESH_STARTUP_UNAVAILABLE".to_owned());
    }
    parse_startup_plan(&output.stdout)
}

fn parse_startup_plan(bytes: &[u8]) -> Result<serde_json::Value, String> {
    let plan: serde_json::Value = serde_json::from_slice(bytes)
        .map_err(|_| "FRESH_STARTUP_UNAVAILABLE".to_owned())?;
    let values = plan["env"].as_object().ok_or("FRESH_STARTUP_UNAVAILABLE")?;
    let allowed = ["AGENTSTACK_RUNTIME_MODE", "AGENTSTACK_FRESH_CLIENT_CONTEXT",
        "ORRERY_FRESH_MAIL_INSTANCE_ID", "AGENTSTACK_HOME", "AGENTSTACK_PYTHON",
        "AGENTSTACK_CLIENT_CONFIG", "AGENTSTACK_GLOBAL_SERVER_CONFIG",
        "ORRERY_DASHBOARD_URL", "TMUX_TMPDIR"];
    if values.iter().any(|(k,v)| !allowed.contains(&k.as_str()) || !v.is_string())
        || !plan["identity"].is_object()
        || !matches!(plan["identity"]["runtime_mode"].as_str(), Some("legacy" | "global" | "fresh"))
        || plan["env"]["AGENTSTACK_RUNTIME_MODE"] != plan["identity"]["runtime_mode"] {
        return Err("FRESH_STARTUP_UNAVAILABLE".to_owned());
    }
    if plan["identity"]["runtime_mode"] == "fresh" {
        for key in ["mail_instance_id", "context_digest", "host_epoch"] {
            if plan["identity"][key].as_str().unwrap_or("").is_empty() {
                return Err("FRESH_STARTUP_UNAVAILABLE".to_owned());
            }
        }
    }
    Ok(plan)
}

#[cfg(any(not(windows), test))]
fn backend_response_matches(response: &[u8], plan: &serde_json::Value) -> bool {
    if plan["identity"]["runtime_mode"] != "fresh" {
        let status = String::from_utf8_lossy(response);
        return status.starts_with("HTTP/1.0 200") || status.starts_with("HTTP/1.1 200");
    }
    let Some(end) = response.windows(4).position(|w| w == b"\r\n\r\n") else { return false; };
    let status = String::from_utf8_lossy(&response[..end]);
    if !status.starts_with("HTTP/1.0 200") && !status.starts_with("HTTP/1.1 200") { return false; }
    let Ok(body) = serde_json::from_slice::<serde_json::Value>(&response[end+4..]) else { return false; };
    body["backend"] == "ok" && body["boot"].is_string() && body["runtime"] == plan["identity"]
}

#[cfg(not(windows))]
fn backend_online() -> Result<bool, String> {
    let plan = startup_plan()?;
    let address = SocketAddr::from(([127, 0, 0, 1], 8791));
    let mut stream = match TcpStream::connect_timeout(&address, Duration::from_millis(500)) {
        Ok(stream) => stream,
        Err(error) if error.kind() == std::io::ErrorKind::ConnectionRefused => return Ok(false),
        Err(_) => return Err("FRESH_BACKEND_UNAVAILABLE".to_owned()),
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    let path = if plan["identity"]["runtime_mode"] == "fresh" { "/telemetry/health" } else { "/cockpit.html" };
    stream.write_all(format!("GET {path} HTTP/1.0\r\nHost: 127.0.0.1:8791\r\nConnection: close\r\n\r\n").as_bytes())
        .map_err(|_| "FRESH_BACKEND_UNAVAILABLE".to_owned())?;
    if plan["identity"]["runtime_mode"] != "fresh" {
        // Keep the legacy header-only probe: cockpit.html is much larger
        // than the bounded fresh JSON health response.
        let mut response = [0_u8;64];
        let count = stream.read(&mut response).map_err(|_| "FRESH_BACKEND_UNAVAILABLE".to_owned())?;
        return if backend_response_matches(&response[..count], &plan) { Ok(true) }
            else { Err("FRESH_BACKEND_IDENTITY_MISMATCH".to_owned()) };
    }
    let mut response = Vec::new();
    stream.take(65537).read_to_end(&mut response).map_err(|_| "FRESH_BACKEND_UNAVAILABLE".to_owned())?;
    if response.len() > 65536 || !backend_response_matches(&response, &plan) {
        return Err("FRESH_BACKEND_IDENTITY_MISMATCH".to_owned());
    }
    Ok(true)
}

// The Mac editor receives the same authenticated display ID as Windows.
// Only the main cockpit can register or launch the bundled helper.
#[cfg(not(windows))]
#[tauri::command]
async fn sticker_registration_token(window: WebviewWindow) -> Option<serde_json::Value> {
    if !cfg!(target_os = "macos") || window.label() != "main" || window.url().ok()?.as_str() != BACKEND_URL {
        return None;
    }
    tauri::async_runtime::spawn_blocking(|| {
        let url = Url::parse(BACKEND_URL).ok()?;
        let address = SocketAddr::new(url.host_str()?.parse().ok()?, url.port()?);
        let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(500)).ok()?;
        stream.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
        stream.set_write_timeout(Some(Duration::from_millis(500))).ok()?;
        write!(stream, "POST /telemetry/sticker/main-token HTTP/1.0\r\nHost: {address}\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}").ok()?;
        let mut bytes = Vec::new();
        stream.take(4096).read_to_end(&mut bytes).ok()?;
        let end = bytes.windows(4).position(|w| w == b"\r\n\r\n")?;
        if !bytes.starts_with(b"HTTP/1.0 200 ") && !bytes.starts_with(b"HTTP/1.1 200 ") {
            return None;
        }
        serde_json::from_slice(&bytes[end+4..]).ok()
    }).await.ok().flatten()
}

#[cfg(not(windows))]
#[tauri::command]
fn sticker_sync(app: AppHandle, window: WebviewWindow, action: String, key: Option<String>) -> Result<(), String> {
    if window.label() != "main" || window.url().map_err(|e| e.to_string())?.as_str() != BACKEND_URL {
        return Err("main cockpit required".into());
    }
    match (action.as_str(), key.as_deref()) {
        ("scan", None) => (),
        ("close", Some(raw)) if serde_json::from_str(raw).ok().as_ref()
            .is_some_and(sticker_model::valid_sync_key) => (),
        _ => return Err("invalid sticker action".into()),
    }
    #[cfg(target_os = "macos")]
    sticker_reply::reconcile(&app, key).map_err(|e| e.to_string())?;
    Ok(())
}

// The page's answer to one request from the native sticker helper.
#[cfg(not(windows))]
#[tauri::command]
fn sticker_answer(window: WebviewWindow, ack: String, result: serde_json::Value) -> Result<(), String> {
    if window.label() != "main" || window.url().map_err(|e| e.to_string())?.as_str() != BACKEND_URL {
        return Err("main cockpit required".into());
    }
    #[cfg(target_os = "macos")]
    sticker_reply::answer(&ack, result.to_string());
    #[cfg(not(target_os = "macos"))]
    let _ = (ack, result);
    Ok(())
}

// The helper exits with this after reporting that it showed nothing.
#[cfg(target_os = "macos")]
const STICKER_NOT_SHOWN: i32 = 3;

// Wait for the short-lived launcher, not the lifetime of the AppKit panels.
// One kernel wait per display. Never block on an inherited pipe after exit.
#[cfg(target_os = "macos")]
fn sticker_helper_ack(mut child: std::process::Child, input: &[u8]) -> Option<serde_json::Value> {
    use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
    let ready = (|| -> std::io::Result<Option<i32>> {
        // SAFETY: a successful kqueue returns a new descriptor owned here.
        let fd = unsafe { libc::kqueue() };
        if fd < 0 {
            return Err(std::io::Error::last_os_error());
        }
        let queue = unsafe { OwnedFd::from_raw_fd(fd) };
        let mut stdin = child.stdin.take().ok_or_else(|| std::io::Error::other("missing helper input"))?;
        let stdout = child.stdout.as_ref().ok_or_else(|| std::io::Error::other("missing helper output"))?;
        // SAFETY: only the parent's two live pipe ends are changed.
        for pipe in [stdin.as_raw_fd(), stdout.as_raw_fd()] {
            if unsafe { libc::fcntl(pipe, libc::F_SETFL, libc::O_NONBLOCK) } < 0 {
                return Err(std::io::Error::last_os_error());
            }
        }
        stdin.write_all(input)?;
        drop(stdin);
        let watch = libc::kevent {
            ident: child.id() as _, filter: libc::EVFILT_PROC,
            flags: libc::EV_ADD | libc::EV_ONESHOT, fflags: libc::NOTE_EXIT,
            data: 0, udata: std::ptr::null_mut(),
        };
        let mut event = std::mem::MaybeUninit::<libc::kevent>::uninit();
        let limit = libc::timespec { tv_sec: 3, tv_nsec: 0 };
        // SAFETY: one initialized change and one writable event slot. Check
        // actual process status even if exit raced registration or EV_ERROR.
        unsafe { libc::kevent(queue.as_raw_fd(), &watch, 1, event.as_mut_ptr(), 1, &limit) };
        Ok(child.try_wait()?.and_then(|status| status.code()))
    })();
    if matches!(ready, Ok(Some(STICKER_NOT_SHOWN))) {
        return Some(serde_json::json!({"status":"display_failed"}));
    }
    if !matches!(ready, Ok(Some(0))) {
        let _ = child.kill();
        let _ = child.wait();
        return None;
    }
    let mut bytes = Vec::new();
    child.stdout.take()?.take(4096).read_to_end(&mut bytes).ok()?;
    serde_json::from_slice(&bytes).ok()
}

#[cfg(not(windows))]
#[tauri::command]
async fn sticker_show(window: WebviewWindow, request: serde_json::Value) -> Option<serde_json::Value> {
    if window.label() != "main" || window.url().ok()?.as_str() != BACKEND_URL {
        return None;
    }
    let display = sticker_model::validate_request(&request).ok()?;
    if !display.verified_peer || display.items[0].id != display.request_id {
        return None;
    }
    #[cfg(not(target_os = "macos"))]
    return None;

    #[cfg(target_os = "macos")]
    {
        tauri::async_runtime::spawn_blocking(move || {
            use std::process::{Command, Stdio};
            let editor = std::env::current_exe().ok()?.parent()?.parent()?
                .join("Helpers/Annotations.app/Contents/MacOS/orrery-annotate");
            let mut item = display.items[0].to_json();
            if let Some(sync) = display.sync { item["sync"] = sync; }
            let input = serde_json::json!({"display":0,"seconds":600,"items":[item]});
            let child = Command::new(editor).arg("peer-stickers")
                .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().ok()?;
            // A missing ACK after launch cannot prove the panel was never shown.
            let Some(ack) = sticker_helper_ack(child, input.to_string().as_bytes()) else {
                return Some(serde_json::json!({"status":"unconfirmed"}));
            };
            if ack["status"] == "display_failed" {
                return Some(ack);
            }
            (ack["status"] == "shown" && ack["ids"] == serde_json::json!([display.request_id])).then_some(ack)
        }).await.ok().flatten()
    }
}

fn navigate(window: &WebviewWindow, url: &str) -> Result<(), String> {
    let url = Url::parse(url).map_err(|error| error.to_string())?;
    window.navigate(url).map_err(|error| error.to_string())
}

#[tauri::command]
async fn retry_backend(window: WebviewWindow) -> Result<bool, String> {
    #[cfg(windows)]
    return windows_backend::connect(window).await;

    #[cfg(not(windows))]
    retry_sidecar(window)
}

#[cfg(not(windows))]
fn retry_sidecar(window: WebviewWindow) -> Result<bool, String> {
    if !backend_online()? {
        return Ok(false);
    }

    navigate(&window, BACKEND_URL)?;
    Ok(true)
}

fn verify_restarted_backend(status: serde_json::Value, boot: &str, commit: &str) -> Result<serde_json::Value, String> {
    if status["state"] == "current"
        && status["running_commit"] == commit
        && status["boot"].as_str().is_some_and(|new_boot| new_boot != boot)
    {
        Ok(status)
    } else {
        Err("Could not confirm that the updated backend started.".to_owned())
    }
}

fn stopped_backend_identity(result: &serde_json::Value) -> Result<(&str, &str), String> {
    if let ("stopped", Some(boot), Some(commit)) = (
        result["state"].as_str().unwrap_or_default(),
        result["boot"].as_str(),
        result["installed_commit"].as_str(),
    ) {
        Ok((boot, commit))
    } else {
        Err("The backend did not confirm it stopped.".to_owned())
    }
}

#[cfg(not(windows))]
fn sidecar_lifecycle(action: &str, args: &[&str]) -> Result<String, String> {
    let (python, script) = backend_sidecar_paths()?;
    let helper = script.with_file_name("backend_lifecycle.py");
    let plan = startup_plan()?;
    let mut command = std::process::Command::new(python);
    command.arg(helper).args([action, "8791"]).arg(plan["identity"].to_string()).args(args);
    let output = command.output().map_err(|_| "Could not run the backend lifecycle helper.")?;
    if !output.status.success() {
        let detail = String::from_utf8_lossy(&output.stderr);
        return Err(detail.lines().last().unwrap_or("Backend restart failed.").to_owned());
    }
    String::from_utf8(output.stdout).map_err(|_| "Invalid backend lifecycle response.".to_owned())
}

#[cfg(not(windows))]
fn backend_status() -> Result<serde_json::Value, String> {
    let result = sidecar_lifecycle("status", &[])?;
    serde_json::from_str(&result).map_err(|_| "Invalid backend version response.".to_owned())
}

#[cfg(not(windows))]
fn restart_backend(boot: &str, commit: &str, automatic: bool) -> Result<serde_json::Value, String> {
    let intent = if automatic { "automatic" } else { "manual" };
    let output = sidecar_lifecycle("stop", &[boot, commit, intent])?;
    let result: serde_json::Value = serde_json::from_str(&output).map_err(|_| "Invalid backend restart response.")?;
    if matches!(result["state"].as_str(), Some("busy" | "spent")) {
        return Ok(result);
    }
    if !automatic && result["state"] == "current" && result["restarted"] == false {
        return Ok(result);
    }
    let (boot, commit) = stopped_backend_identity(&result)?;
    if !backend_online()? {
        spawn_backend_sidecar()?;
    }
    let deadline = std::time::Instant::now() + Duration::from_secs(35);
    while std::time::Instant::now() < deadline {
        if let Ok(status) = backend_status() {
            if let Ok(current) = verify_restarted_backend(status, boot, commit) {
                return Ok(current);
            }
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    Err("The updated backend did not become ready. See the ORRERY backend log.".to_owned())
}

#[tauri::command]
async fn check_backend_version(window: WebviewWindow) -> Result<serde_json::Value, String> {
    if window.label() != "main" {
        return Err("Backend version is only available in the main window.".to_owned());
    }
    tauri::async_runtime::spawn_blocking(|| {
        #[cfg(windows)]
        { windows_backend::backend_status() }
        #[cfg(not(windows))]
        { backend_status() }
    }).await.map_err(|error| error.to_string())?
}

#[tauri::command]
async fn restart_cockpit_backend(
    window: WebviewWindow, boot: String, commit: String, running_commit: String,
    automatic: bool, waited: Vec<String>,
) -> Result<serde_json::Value, String> {
    if window.label() != "main" {
        return Err("Backend restart is only available in the main window.".to_owned());
    }
    tauri::async_runtime::spawn_blocking(move || {
        static RESTART: std::sync::Mutex<()> = std::sync::Mutex::new(());
        let Ok(_guard) = RESTART.try_lock() else {
            return Ok(serde_json::json!({"state":"busy","operations":[]}));
        };
        #[cfg(windows)]
        let result = windows_backend::restart_backend(&boot, &commit, automatic);
        #[cfg(not(windows))]
        let result = restart_backend(&boot, &commit, automatic);
        if automatic && !matches!(&result, Ok(value) if matches!(value["state"].as_str(), Some("busy" | "spent"))) {
            let entry = serde_json::json!({
                "boot": boot, "running_commit": running_commit, "installed_commit": commit,
                "waited": waited, "error": result.as_ref().err(),
            }).to_string();
            #[cfg(windows)]
            let logged = windows_backend::record_backend_restart(&entry);
            #[cfg(not(windows))]
            let logged = sidecar_lifecycle("record", &[&entry]);
            if let Err(reason) = logged {
                eprintln!("Could not record the backend restart: {reason}");
            }
        }
        result
    }).await.map_err(|error| error.to_string())?
}

#[tauri::command]
fn active_hotkey(binding: State<'_, HotkeyBinding>) -> String {
    binding.0.clone()
}

// Reading the pasteboard belongs to the app, not to the backend.
//
// A browser never learns where a pasted file lives, so the path has to come
// from the pasteboard itself — and whoever reads it must hold a live window
// server session. The Python backend outlives the app that spawns it (browsers
// share it), so it drifts into being an orphan of a long-dead app and then
// reports an empty pasteboard forever: on 2026-08-24 an eight-day-old sidecar
// answered [] for a two-file Finder copy that a freshly started one read
// correctly. The app process cannot drift that way — it *is* the GUI session —
// so the read lives here and the HTTP endpoint stays only as the fallback for
// cockpits opened in an ordinary browser.
#[cfg(target_os = "macos")]
const CLIPBOARD_FILES_JXA: &str = include_str!("../../../bridge/clipboard_mac.jxa");

#[cfg(target_os = "macos")]
#[tauri::command]
async fn clipboard_file_paths(attachments: Option<bool>) -> Result<serde_json::Value, String> {
    let snapshot = attachments.unwrap_or(false);
    tauri::async_runtime::spawn_blocking(move || {
        let output = std::process::Command::new("/usr/bin/osascript")
            .args(["-l", "JavaScript", "-e", CLIPBOARD_FILES_JXA, "--",
                if snapshot { "snapshot" } else { "paths" }])
            .output()
            .map_err(|error| format!("pasteboard reader could not run: {error}"))?;
        if !output.status.success() {
            return Err("pasteboard reader failed".to_owned());
        }
        let mut parsed: serde_json::Value = serde_json::from_slice(&output.stdout)
            .map_err(|error| format!("pasteboard reader returned non-JSON: {error}"))?;
        if parsed["changeCount"].as_i64() == Some(0) {
            return Err("pasteboard reports no change count (no window server session)".to_owned());
        }
        if snapshot {
            Ok(parsed)
        } else {
            Ok(parsed.get_mut("files").map(serde_json::Value::take)
                .unwrap_or_else(|| serde_json::json!([])))
        }
    }).await.map_err(|error| format!("pasteboard reader did not finish: {error}"))?
}

#[cfg(not(target_os = "macos"))]
#[tauri::command]
async fn clipboard_file_paths(attachments: Option<bool>) -> Result<serde_json::Value, String> {
    let _ = attachments;
    Err("pasteboard files are only available on macOS".to_owned())
}

#[cfg(target_os = "macos")]
#[tauri::command]
async fn pick_attachment_paths(app: AppHandle) -> Result<Vec<String>, String> {
    use objc2_app_kit::{NSModalResponseOK, NSOpenPanel};
    use objc2_foundation::MainThreadMarker;

    let (send, receive) = std::sync::mpsc::sync_channel(1);
    app.run_on_main_thread(move || {
        let result = MainThreadMarker::new().map(|marker| {
            let panel = NSOpenPanel::openPanel(marker);
            panel.setCanChooseFiles(true);
            panel.setCanChooseDirectories(false);
            panel.setAllowsMultipleSelection(true);
            if panel.runModal() != NSModalResponseOK {
                return Vec::new();
            }
            panel.URLs().iter().filter_map(|url| url.path().map(|path| path.to_string())).collect()
        }).ok_or_else(|| "File picker requires the main thread".to_owned());
        let _ = send.send(result);
    }).map_err(|error| error.to_string())?;
    tauri::async_runtime::spawn_blocking(move || receive.recv())
        .await.map_err(|error| error.to_string())?
        .map_err(|error| error.to_string())?
}

#[cfg(not(target_os = "macos"))]
#[tauri::command]
async fn pick_attachment_paths() -> Result<Vec<String>, String> {
    Err("Native attachment picker is only available on macOS".to_owned())
}

// Opening links from a pane belongs to the app for the same reason as the
// pasteboard: on 2026-09-25 a sidecar left from 2026-09-18 ran `open` for every
// click and answered "opened" while nothing opened, and a freshly started one
// worked. The backend endpoints stay as the fallback for browser-hosted
// cockpits. The rules match the backend's: web URLs only; paths must be
// absolute or ~-relative and exist. Regular HTML uses its OS association.
fn url_opener_args(url: &str) -> Result<Vec<String>, String> {
    if url.len() > 4096 || url.chars().any(|ch| ch.is_whitespace() || ch.is_control()) {
        return Err("url is empty, too long, or contains whitespace".to_owned());
    }
    let parsed = Url::parse(url).map_err(|error| format!("invalid url: {error}"))?;
    if !matches!(parsed.scheme(), "http" | "https") || parsed.host_str().is_none() {
        return Err("only http(s) URLs can be opened".to_owned());
    }
    Ok(vec![url.to_owned()])
}

fn reveal_opener_args(raw: &str, home: Option<&Path>) -> Result<(String, Vec<String>), String> {
    if raw.is_empty() || raw.len() > 4096 || raw.contains('\0') {
        return Err("path is required".to_owned());
    }
    if !(raw.starts_with('/') || raw.starts_with('~')) {
        return Err("path must be absolute or start with ~".to_owned());
    }
    let path = expand_user_path(raw, home).ok_or("path could not be expanded")?;
    if !path.exists() {
        return Err("no such path".to_owned());
    }
    let shown = path.to_string_lossy().into_owned();
    // For directories, only a plain folder is opened. `open` on a bundle (.app and the like)
    // launches it, and a symlink may lead into one: both are revealed, as the
    // backend does (orrery_backend.reveal_in_finder).
    let is_link = std::fs::symlink_metadata(&path)
        .map(|meta| meta.file_type().is_symlink())
        .unwrap_or(false);
    if !is_link && path.is_file()
        && path.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| ext.eq_ignore_ascii_case("html"))
    {
        Ok(("html".to_owned(), vec![shown]))
    } else if !path.is_dir() {
        Ok(("file".to_owned(), vec!["-R".to_owned(), shown]))
    } else if is_link || is_mac_bundle(&path) {
        Ok(("bundle".to_owned(), vec!["-R".to_owned(), shown]))
    } else {
        Ok(("dir".to_owned(), vec![shown]))
    }
}

const MAC_BUNDLE_SUFFIXES: &[&str] = &[
    "app", "appex", "bundle", "framework", "plugin", "kext", "prefpane", "saver", "xpc",
    "qlgenerator", "mdimporter", "component", "action", "workflow", "pkg", "mpkg",
    "photoslibrary", "musiclibrary", "rtfd", "playground", "xcodeproj", "xcworkspace",
    "scptd", "docset",
];

fn is_mac_bundle(path: &Path) -> bool {
    let real = std::fs::canonicalize(path).unwrap_or_else(|_| path.to_path_buf());
    if !real.is_dir() {
        return false;
    }
    let suffix = real
        .extension()
        .map(|ext| ext.to_string_lossy().to_lowercase())
        .unwrap_or_default();
    MAC_BUNDLE_SUFFIXES.contains(&suffix.as_str()) || real.join("Contents/Info.plist").is_file()
}

#[cfg(target_os = "macos")]
fn run_open(args: &[String]) -> Result<(), String> {
    let output = std::process::Command::new("/usr/bin/open")
        .args(args)
        .stdin(std::process::Stdio::null())
        .output()
        .map_err(|error| format!("open could not run: {error}"))?;
    if output.status.success() {
        Ok(())
    } else {
        Err(format!(
            "open failed: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        ))
    }
}

#[cfg(not(target_os = "macos"))]
fn run_open(_: &[String]) -> Result<(), String> {
    Err("opening from the app is only available on macOS".to_owned())
}

#[tauri::command]
fn open_external_url(url: String) -> Result<(), String> {
    run_open(&url_opener_args(url.trim())?)
}

#[tauri::command]
fn reveal_local_path(path: String) -> Result<String, String> {
    let (kind, args) = reveal_opener_args(&path, home_directory().as_deref())?;
    run_open(&args)?;
    Ok(kind)
}

// Pane windows: one session taken out of the cockpit into its own window.
// WKWebView drops window.open, so the cockpit asks the app for the window and
// the app loads the same cockpit page in solo mode from the caller's own
// origin. The window is one more websocket peer on the backend's existing
// recorder; closing it tells the main window, which attaches the session again.
const PANE_WINDOW_PREFIX: &str = "pane-";
const PANE_WINDOW_CLOSED_EVENT: &str = "orrery://pane-window-closed";

fn pane_session_ok(session: &str) -> bool {
    !session.is_empty()
        && session.len() <= 200
        && !session.chars().any(|ch| ch.is_control())
}

// Which backend a cockpit window talks to: its origin plus an explicit ?ws=
// override. Two backends can each have a session with the same name, so the
// window label covers both.
fn pane_backend_scope(origin: &Url) -> String {
    let ws = origin
        .query_pairs()
        .find(|(key, _)| key == "ws")
        .map(|(_, value)| value.into_owned())
        .unwrap_or_default();
    format!(
        "{}://{}:{}\n{ws}",
        origin.scheme(),
        origin.host_str().unwrap_or_default(),
        origin.port_or_known_default().unwrap_or_default()
    )
}

// FNV-1a keeps the label short and within the characters labels accept
// (a-zA-Z, 0-9, '-', '/', ':' and '_') for any session name.
fn pane_window_label(origin: &Url, session: &str) -> String {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in pane_backend_scope(origin)
        .bytes()
        .chain(std::iter::once(0))
        .chain(session.bytes())
    {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    format!("{PANE_WINDOW_PREFIX}{hash:016x}")
}

// Every cockpit window loads a page of the caller's own local origin, keeping
// only the caller's ?ws= backend override next to its own query.
fn cockpit_window_url(origin: &Url, path: &str, pairs: &[(&str, &str)]) -> Result<Url, String> {
    if origin.scheme() != "http" || !matches!(origin.host_str(), Some("127.0.0.1" | "localhost")) {
        return Err("cockpit windows open only from the local cockpit".to_owned());
    }
    let mut url = origin.clone();
    url.set_path(path);
    url.set_fragment(None);
    let ws = origin
        .query_pairs()
        .find(|(key, _)| key == "ws")
        .map(|(_, value)| value.into_owned());
    {
        let mut query = url.query_pairs_mut();
        query.clear();
        for (key, value) in pairs {
            query.append_pair(key, value);
        }
        if let Some(ws) = ws.as_deref() {
            query.append_pair("ws", ws);
        }
    }
    Ok(url)
}

fn pane_window_url(origin: &Url, session: &str) -> Result<Url, String> {
    cockpit_window_url(origin, "/cockpit.html", &[("solo", "1"), ("session", session)])
}

// Builds a cockpit window, or brings back the one already open under the
// label. `closed` is sent to the main window when it goes away.
// Keep the commands that call this builder asynchronous. On Windows, creating
// a WebView2 window from a synchronous Tauri command can deadlock.
#[allow(clippy::too_many_arguments)]
fn open_cockpit_window(
    app: &AppHandle,
    label: &str,
    url: Url,
    title: String,
    closed: serde_json::Value,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
) -> Result<(), String> {
    if let Some(existing) = app.get_webview_window(label) {
        let _ = existing.unminimize();
        let _ = existing.show();
        return existing.set_focus().map_err(|error| error.to_string());
    }
    let pane = WebviewWindowBuilder::new(app, label, WebviewUrl::External(url))
        .title(title)
        .inner_size(width.clamp(360.0, 4000.0), height.clamp(240.0, 3000.0))
        .min_inner_size(360.0, 240.0)
        .build()
        .map_err(|error| error.to_string())?;
    if x.is_finite() && y.is_finite() {
        let _ = pane.set_position(LogicalPosition::new(x, y));
    }
    let _ = pane.set_size(LogicalSize::new(
        width.clamp(360.0, 4000.0),
        height.clamp(240.0, 3000.0),
    ));
    let notifier = app.clone();
    pane.on_window_event(move |event| {
        if let WindowEvent::Destroyed = event {
            let _ = notifier.emit_to("main", PANE_WINDOW_CLOSED_EVENT, closed.clone());
        }
    });
    Ok(())
}

#[tauri::command]
async fn open_pane_window(
    app: AppHandle,
    window: WebviewWindow,
    session: String,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
) -> Result<(), String> {
    if !pane_session_ok(&session) {
        return Err("invalid session name".to_owned());
    }
    let origin = window.url().map_err(|error| error.to_string())?;
    let url = pane_window_url(&origin, &session)?;
    let label = pane_window_label(&origin, &session);
    // The payload carries the window's own address so the cockpit can tell
    // which backend it belonged to: the same session name on another backend
    // is another window.
    let closed = serde_json::json!({ "session": session, "url": url.as_str() });
    open_cockpit_window(&app, &label, url, format!("{session} · ORRERY"), closed, x, y, width, height)
}

// Focus and close resolve the label from the caller's own address, so a
// cockpit on one backend never reaches another backend's window. The pane
// window's address carries the same origin and ?ws= as the cockpit's.
fn caller_pane_label(window: &WebviewWindow, session: &str) -> Result<String, String> {
    let origin = window.url().map_err(|error| error.to_string())?;
    Ok(pane_window_label(&origin, session))
}

#[tauri::command]
fn focus_pane_window(app: AppHandle, window: WebviewWindow, session: String) -> Result<(), String> {
    let pane = app
        .get_webview_window(&caller_pane_label(&window, &session)?)
        .ok_or("no such pane window")?;
    let _ = pane.unminimize();
    let _ = pane.show();
    pane.set_focus().map_err(|error| error.to_string())
}

#[tauri::command]
fn close_pane_window(app: AppHandle, window: WebviewWindow, session: String) -> Result<(), String> {
    match app.get_webview_window(&caller_pane_label(&window, &session)?) {
        Some(pane) => pane.close().map_err(|error| error.to_string()),
        None => Ok(()),
    }
}

// Tour windows: a tour checklist (cockpit_tour.js) in a window of its own,
// tour.html?tour=<id>, a page with the checklist alone. The label keeps the pane- prefix so the
// pane capability covers it; the key starts with a control character, which no
// session name may contain, so a tour never takes a pane's window.
fn tour_id_ok(tour: &str) -> bool {
    !tour.is_empty()
        && tour.len() <= 64
        && tour.chars().all(|ch| ch.is_ascii_alphanumeric() || ch == '-' || ch == '_')
}

fn tour_window_key(tour: &str) -> String {
    format!("\u{1}tour\u{1}{tour}")
}

fn tour_window_url(origin: &Url, tour: &str) -> Result<Url, String> {
    if !tour_id_ok(tour) {
        return Err("invalid tour id".to_owned());
    }
    cockpit_window_url(origin, "/tour.html", &[("tour", tour)])
}

#[tauri::command]
async fn open_tour_window(
    app: AppHandle,
    window: WebviewWindow,
    tour: String,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
) -> Result<(), String> {
    let origin = window.url().map_err(|error| error.to_string())?;
    let url = tour_window_url(&origin, &tour)?;
    let label = pane_window_label(&origin, &tour_window_key(&tour));
    let closed = serde_json::json!({ "tour": tour, "url": url.as_str() });
    open_cockpit_window(&app, &label, url, "Tour · ORRERY".to_owned(), closed, x, y, width, height)
}

#[tauri::command]
fn close_tour_window(app: AppHandle, window: WebviewWindow, tour: String) -> Result<(), String> {
    if !tour_id_ok(&tour) {
        return Err("invalid tour id".to_owned());
    }
    let origin = window.url().map_err(|error| error.to_string())?;
    match app.get_webview_window(&pane_window_label(&origin, &tour_window_key(&tour))) {
        Some(pane) => pane.close().map_err(|error| error.to_string()),
        None => Ok(()),
    }
}

// Whether this backend's window for the tour is still there: the cockpit asks
// while the tour is out, in case a close notice went unheard.
#[tauri::command]
fn tour_window_exists(app: AppHandle, window: WebviewWindow, tour: String) -> Result<bool, String> {
    if !tour_id_ok(&tour) {
        return Err("invalid tour id".to_owned());
    }
    let origin = window.url().map_err(|error| error.to_string())?;
    Ok(app
        .get_webview_window(&pane_window_label(&origin, &tour_window_key(&tour)))
        .is_some())
}

fn native_theme(preference: &str) -> Result<Option<Theme>, String> {
    match preference {
        "dark" => Ok(Some(Theme::Dark)),
        "light" => Ok(Some(Theme::Light)),
        "system" => Ok(None),
        _ => Err(format!("unknown color theme preference: {preference}")),
    }
}

#[cfg(target_os = "macos")]
fn set_dock_icon(app: &AppHandle, resolved: &str) -> Result<(), String> {
    use objc2::AllocAnyThread;
    use objc2_app_kit::{NSApplication, NSImage};
    use objc2_foundation::{MainThreadMarker, NSData};

    let bytes: &'static [u8] = match resolved {
        "dark" => include_bytes!("../icons/icon.png"),
        "light" => include_bytes!("../icons/icon-light.png"),
        _ => return Err(format!("unknown resolved color theme: {resolved}")),
    };
    app.run_on_main_thread(move || {
        let Some(marker) = MainThreadMarker::new() else {
            eprintln!("failed to update ORRERY Dock icon off the main thread");
            return;
        };
        let data = NSData::with_bytes(bytes);
        let Some(icon) = NSImage::initWithData(NSImage::alloc(), &data) else {
            eprintln!("failed to decode ORRERY Dock icon");
            return;
        };
        let application = NSApplication::sharedApplication(marker);
        unsafe { application.setApplicationIconImage(Some(&icon)) };
    })
    .map_err(|error| error.to_string())
}

#[cfg(not(target_os = "macos"))]
fn set_dock_icon(_: &AppHandle, resolved: &str) -> Result<(), String> {
    match resolved {
        "dark" | "light" => Ok(()),
        _ => Err(format!("unknown resolved color theme: {resolved}")),
    }
}

#[tauri::command]
fn set_native_color_theme(
    app: AppHandle,
    window: WebviewWindow,
    preference: String,
    resolved: String,
) -> Result<(), String> {
    window
        .set_theme(native_theme(&preference)?)
        .map_err(|error| error.to_string())?;
    set_dock_icon(&app, &resolved)
}

fn home_directory() -> Option<PathBuf> {
    std::env::var_os("HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
}

fn expand_user_path(value: &str, home: Option<&Path>) -> Option<PathBuf> {
    let value = value.trim();
    if value.is_empty() {
        return None;
    }

    if value == "~" {
        return home.map(Path::to_path_buf);
    }
    if let Some(relative) = value.strip_prefix("~/") {
        return home.map(|directory| directory.join(relative));
    }

    Some(PathBuf::from(value))
}

#[cfg(any(not(windows), test))]
fn load_orrery_config(home: Option<&Path>) -> HashMap<String, serde_json::Value> {
    let Some(home) = home else {
        return HashMap::new();
    };
    let path = home.join(CONFIG_RELATIVE_PATH);
    let contents = match fs::read_to_string(&path) {
        Ok(contents) => contents,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return HashMap::new(),
        Err(error) => {
            eprintln!("ORRERY config unreadable at {}: {error}", path.display());
            return HashMap::new();
        }
    };

    match serde_json::from_str::<serde_json::Value>(&contents) {
        Ok(serde_json::Value::Object(values)) => values.into_iter().collect(),
        Ok(_) => {
            eprintln!(
                "ORRERY config must contain a top-level JSON object: {}",
                path.display()
            );
            HashMap::new()
        }
        Err(error) => {
            eprintln!(
                "ORRERY config is invalid JSON at {}: {error}",
                path.display()
            );
            HashMap::new()
        }
    }
}

#[cfg(not(windows))]
fn env_path(name: &str, home: Option<&Path>) -> Option<PathBuf> {
    std::env::var(name)
        .ok()
        .and_then(|value| expand_user_path(&value, home))
}

#[cfg(any(not(windows), test))]
fn config_path(
    config: &HashMap<String, serde_json::Value>,
    name: &str,
    home: Option<&Path>,
) -> Option<PathBuf> {
    config
        .get(name)
        .and_then(serde_json::Value::as_str)
        .and_then(|value| expand_user_path(value, home))
}

#[cfg(not(windows))]
fn backend_sidecar_paths() -> Result<(PathBuf, PathBuf), String> {
    let home = home_directory();
    let config = load_orrery_config(home.as_deref());
    let root = env_path("AGENTSTACK_ORRERY_ROOT", home.as_deref())
        .or_else(|| config_path(&config, "orrery_root", home.as_deref()));

    let python = env_path("ORRERY_BACKEND_PYTHON", home.as_deref()).or_else(|| {
        root.as_ref()
            .map(|path| path.join("bridge/.venv/bin/python"))
    });
    let script = env_path("ORRERY_BACKEND_SCRIPT", home.as_deref()).or_else(|| {
        root.as_ref()
            .map(|path| path.join("bridge/orrery_backend.py"))
    });

    match (python, script) {
        (Some(python), Some(script)) => Ok((python, script)),
        _ => Err(format!(
            "backend location is not configured; set AGENTSTACK_ORRERY_ROOT or \
             ORRERY_BACKEND_PYTHON and ORRERY_BACKEND_SCRIPT, or add orrery_root to ~/{CONFIG_RELATIVE_PATH}"
        )),
    }
}

#[cfg(not(windows))]
fn backend_log_stdio() -> (std::process::Stdio, std::process::Stdio) {
    let log = home_directory().map(|home| home.join("Library/Logs/ORRERY/backend.log"));
    let opened = log.and_then(|path| backend_log::open(&path).ok());
    match opened.and_then(|file| Some((file.try_clone().ok()?, file))) {
        Some((out, err)) => (out.into(), err.into()),
        None => (std::process::Stdio::null(), std::process::Stdio::null()),
    }
}

// Spawn the backend as a detached sidecar. The process intentionally outlives
// the app (browsers and other clients share the same backend); it is cheap
// while idle and attaches tmux sessions lazily.
#[cfg(not(windows))]
fn spawn_backend_sidecar() -> Result<(), String> {
    let (python, script) = backend_sidecar_paths()?;

    if !python.exists() || !script.exists() {
        return Err(format!(
            "configured backend sidecar unavailable (python: {}, script: {})",
            python.display(),
            script.display()
        ));
    }

    // The sidecar's own diagnostics (opener and pasteboard failures) used to go
    // to /dev/null, so a sidecar that had lost the window server left no trace.
    // It prints only on errors; append them to a per-user log.
    let plan = startup_plan()?;
    let (stdout, stderr) = backend_log_stdio();
    let mut command = std::process::Command::new(&python);
    clean_inherited_env(&mut command);
    for (key,value) in plan["env"].as_object().ok_or("FRESH_STARTUP_UNAVAILABLE")? {
        command.env(key, value.as_str().ok_or("FRESH_STARTUP_UNAVAILABLE")?);
    }
    command
        .arg(&script)
        .stdin(std::process::Stdio::null())
        .stdout(stdout)
        .stderr(stderr);
    let pid = backend_sidecar::spawn(command)
        .map_err(|error| format!("backend sidecar spawn failed: {error}"))?;
    println!("ORRERY backend sidecar: spawned pid {pid}");
    Ok(())
}

fn toggle_window(app: &AppHandle, _shortcut: &Shortcut, event: ShortcutEvent) {
    if event.state != ShortcutState::Pressed {
        return;
    }

    let Some(window) = app.get_webview_window("main") else {
        return;
    };

    match window.is_visible() {
        Ok(true) => {
            let _ = window.hide();
        }
        Ok(false) => {
            let _ = window.show();
            let _ = window.set_focus();
        }
        Err(error) => eprintln!("failed to read ORRERY window visibility: {error}"),
    }
}

#[cfg(any(target_os = "macos", windows))]
const CLOSE_PANE_MENU_ID: &str = "orrery-close-pane";
#[cfg(any(target_os = "macos", windows))]
const CLOSE_ALL_PANES_MENU_ID: &str = "orrery-close-all-panes";

#[cfg(any(target_os = "macos", windows))]
fn desktop_menu(app: &AppHandle) -> tauri::Result<Menu<tauri::Wry>> {
    #[cfg(target_os = "macos")]
    let (close_pane, close_all) = ("Cmd+W", "Cmd+Shift+W");
    #[cfg(windows)]
    let (close_pane, close_all) = ("Alt+W", "Alt+Shift+W");
    let close = MenuItem::with_id(app, CLOSE_PANE_MENU_ID, "Close Pane", true, Some(close_pane))?;
    let close_all = MenuItem::with_id(
        app, CLOSE_ALL_PANES_MENU_ID, "Close All Panes", true, Some(close_all),
    )?;
    #[cfg(windows)]
    {
        // The default menu would take Ctrl+M from the terminal. Alt+F4 is
        // already handled by the window system.
        let file = tauri::menu::Submenu::with_items(app, "File", true, &[&close, &close_all])?;
        Menu::with_items(app, &[&file])
    }
    #[cfg(target_os = "macos")]
    {
        let menu = Menu::default(app)?;
        for item in menu.items()? {
            let Some(submenu) = item.as_submenu() else {
                continue;
            };
            // Tauri puts the predefined Cmd+W in both File and Window on macOS.
            for child in submenu.items()? {
                if let Some(builtin) = child.as_predefined_menuitem() {
                    let title = builtin.text()?.replace('&', "");
                    if title == "Close" || title == "Close Window" {
                        submenu.remove(builtin)?;
                    }
                }
            }
            if submenu.text()? == "File" {
                submenu.prepend_items(&[&close, &close_all])?;
            }
        }
        Ok(menu)
    }
}

#[cfg(any(target_os = "macos", windows))]
fn handle_desktop_close(app: &AppHandle, event: MenuEvent) {
    let close_all = match event.id().as_ref() {
        CLOSE_ALL_PANES_MENU_ID => true,
        CLOSE_PANE_MENU_ID => false,
        _ => return,
    };
    let Some(window) = app.webview_windows().into_values().find(|w| w.is_focused().unwrap_or(false))
    else {
        return;
    };
    if close_all {
        // The main cockpit owns the session list, including detached pane windows.
        // An empty or still-loading cockpit must never fall back to closing the app.
        if let Some(main) = app.get_webview_window("main") {
            let _ = main.eval("window.orreryCloseAllPanes?.()");
        }
        return;
    }
    if window.label() != "main" {
        let _ = window.close();
        return;
    }
    let focused = window.clone();
    let _ = window.eval_with_callback("window.orreryCloseActivePane?.() === true", move |result| {
        if result == "false" {
            let _ = focused.close();
        }
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    // Start on the bundled offline page. No configured HTTP page is loaded
    // until the selected backend identity has been checked.
    let mut context = tauri::generate_context!();
    for window in &mut context.config_mut().app.windows {
        if window.label == "main" { window.url = WebviewUrl::App(PathBuf::from("index.html")); }
    }
    let builder = tauri::Builder::default();
    #[cfg(any(target_os = "macos", windows))]
    let builder = builder.menu(desktop_menu).on_menu_event(handle_desktop_close);
    let builder = builder
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_notification::init())
        .setup(|app| {
            // WebKit can suspend page timers while the Mac's display is off.
            #[cfg(target_os = "macos")]
            {
                let handle = app.handle().clone();
                std::thread::spawn(move || loop {
                    std::thread::sleep(Duration::from_secs(60));
                    let Some(main) = handle.get_webview_window("main") else { break };
                    let _ = main.eval("globalThis.orreryCheckBackendIfDue?.()");
                });
            }
            #[cfg(windows)]
            app.manage(sticker_win::StickerWinState::new());
            #[cfg(target_os = "macos")]
            if let Err(err) = sticker_link::start(app.handle()) {
                eprintln!("Sticker navigation unavailable: {err}");
            }
            let mut active_hotkey = None;
            for (label, shortcut) in hotkey_candidates() {
                match app.global_shortcut().on_shortcut(shortcut, toggle_window) {
                    Ok(()) => {
                        println!("ORRERY global hotkey: {label}");
                        active_hotkey = Some(label);
                        break;
                    }
                    Err(error) => eprintln!("hotkey {label} unavailable: {error}"),
                }
            }

            let active_hotkey = active_hotkey.unwrap_or("unavailable");
            if active_hotkey == "unavailable" {
                eprintln!("no ORRERY global hotkey could be registered");
            }
            app.manage(HotkeyBinding(active_hotkey.to_owned()));

            #[cfg(not(windows))]
            {
                let online = backend_online();
                if matches!(online, Ok(true)) {
                    let window = app.get_webview_window("main").ok_or("ORRERY main window was not created")?;
                    navigate(&window, BACKEND_URL)?;
                } else {
                    // Offline page keeps retrying every 3 s and auto-navigates to
                    // the cockpit once the sidecar is up.
                    match online {
                        Ok(false) => if let Err(reason) = spawn_backend_sidecar() {
                            eprintln!("ORRERY remains offline: {reason}");
                        },
                        Err(reason) => eprintln!("ORRERY remains offline: {reason}"),
                        Ok(true) => {},
                    }
                    let window = app
                        .get_webview_window("main")
                        .ok_or("ORRERY main window was not created")?;
                    navigate(&window, FALLBACK_URL)?;
                }
            }
            Ok(())
        });
    #[cfg(windows)]
    let builder = builder.invoke_handler(tauri::generate_handler![
        retry_backend,
        check_backend_version,
        restart_cockpit_backend,
        active_hotkey,
        clipboard_file_paths,
        pick_attachment_paths,
        open_external_url,
        reveal_local_path,
        set_native_color_theme,
        open_pane_window,
        focus_pane_window,
        close_pane_window,
        open_tour_window,
        close_tour_window,
        tour_window_exists,
        sticker_win::sticker_probe,
        sticker_win::sticker_sync,
        sticker_win::sticker_show,
        sticker_win::sticker_peer_ready,
        sticker_win::sticker_reply_result,
        sticker_win::sticker_registration_token,
        sticker_win::sticker_reply,
        sticker_win::sticker_close,
        sticker_win::sticker_open_reader,
        sticker_win::sticker_resize,
        sticker_win::sticker_ui,
        sticker_win::sticker_demo
    ]);
    #[cfg(not(windows))]
    let builder = builder.invoke_handler(tauri::generate_handler![
        retry_backend,
        check_backend_version,
        restart_cockpit_backend,
        active_hotkey,
        clipboard_file_paths,
        pick_attachment_paths,
        open_external_url,
        reveal_local_path,
        set_native_color_theme,
        open_pane_window,
        focus_pane_window,
        close_pane_window,
        open_tour_window,
        close_tour_window,
        tour_window_exists,
        sticker_registration_token,
        sticker_sync,
        sticker_answer,
        sticker_show
    ]);
    builder
        .run(context)
        .expect("error while running tauri application");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(target_os = "macos")]
    #[test]
    fn sticker_helper_separates_not_shown_from_unknown() {
        use std::process::{Command, Stdio};
        let run = |script: &str| sticker_helper_ack(Command::new("/bin/sh").args(["-c", script])
            .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap(), b"{}")
            .map(|ack| ack["status"].as_str().unwrap().to_owned());
        assert_eq!(run(r#"cat >/dev/null; echo '{"status":"shown"}'"#).as_deref(), Some("shown"));
        assert_eq!(run("cat >/dev/null; exit 3").as_deref(), Some("display_failed"));
        assert_eq!(run("cat >/dev/null; exit 1"), None);
    }

    #[test]
    fn embedded_wsl_script_uses_lf_and_bash_input_strips_carriage_returns() {
        let script = include_str!("wsl-backend.sh");
        assert!(!script.contains('\r'));
        assert_eq!(wsl_script_for_bash(&script.replace('\n', "\r\n")), script);
    }

    #[test]
    fn backend_restart_requires_new_boot_and_requested_commit() {
        let status = serde_json::json!({"state":"current","boot":"new","running_commit":"target"});
        assert!(verify_restarted_backend(status.clone(), "old", "target").is_ok());
        assert!(verify_restarted_backend(status.clone(), "new", "target").is_err());
        assert!(verify_restarted_backend(status, "old", "other").is_err());
    }

    #[test]
    #[cfg(not(windows))]
    fn inherited_session_environment_is_removed_without_losing_saved_settings() {
        let plain = inherited_session_removals(false);
        for key in ["TMUX", "TMUX_PANE", "LC_ALL", "AGENT_NAME", "CLAUDECODE",
                    "MCP_AGENT_MAIL_TOKEN", "CHILD_REGISTRATION_TOKEN",
                    "PARENT_AGENT", "PROJECT_KEY", "PYTHONPATH", "VIRTUAL_ENV",
                    "CODEX_HOME"] {
            assert!(plain.contains(&key), "{key} is not removed");
        }
        assert!(!plain.contains(&"AGENTSTACK_RUNTIME_MODE"));
        assert!(!plain.contains(&"TMUX_TMPDIR"));
        assert!(is_child_codex_home(Some(std::ffi::OsStr::new(
            "/x/runtime/child-agents/Sample.codex-home"))));
        assert!(is_child_codex_home(Some(std::ffi::OsStr::new(
            "/x/clients/abc/providers/codex"))));
        assert!(!is_child_codex_home(Some(std::ffi::OsStr::new("/home/u/.codex"))));

        let session = inherited_session_removals(true);
        for key in ["AGENTSTACK_RUNTIME_MODE", "AGENTSTACK_FRESH_CLIENT_CONTEXT",
                    "ORRERY_FRESH_MAIL_INSTANCE_ID", "AGENTSTACK_CLIENT_CONFIG",
                    "AGENTSTACK_GLOBAL_SERVER_CONFIG", "AGENTSTACK_PROJECT_KEY",
                    "TMUX_TMPDIR", "AGENTSTACK_HOME"] {
            assert!(session.contains(&key), "{key} is not removed in a session");
        }
    }

    #[test]
    fn startup_plan_accepts_a_saved_tmux_temp_directory() {
        let plan = serde_json::json!({"env":{
            "AGENTSTACK_RUNTIME_MODE":"global","TMUX_TMPDIR":"/tmp/saved tmux"},
            "identity":{"runtime_mode":"global"}});
        assert!(parse_startup_plan(&serde_json::to_vec(&plan).unwrap()).is_ok());
        let mut broken = plan.clone();
        broken["env"]["TMUX_TMPDIR"] = serde_json::json!(7);
        assert!(parse_startup_plan(&serde_json::to_vec(&broken).unwrap()).is_err());
    }

    #[test]
    fn fresh_startup_matches_exact_host_pin_and_rejects_extra_environment() {
        let plan = serde_json::json!({"env":{"AGENTSTACK_RUNTIME_MODE":"fresh"},
            "identity":{"runtime_mode":"fresh","mail_instance_id":"I","context_digest":"D","host_epoch":"E"}});
        assert!(parse_startup_plan(&serde_json::to_vec(&plan).unwrap()).is_ok());
        let body = serde_json::json!({"backend":"ok","boot":"B","runtime":plan["identity"]});
        let response = format!("HTTP/1.0 200 OK\r\n\r\n{body}");
        assert!(backend_response_matches(response.as_bytes(), &plan));
        for key in ["mail_instance_id","context_digest","host_epoch"] {
            let mut changed = body.clone(); changed["runtime"][key] = serde_json::json!("other");
            assert!(!backend_response_matches(format!("HTTP/1.0 200 OK\r\n\r\n{changed}").as_bytes(), &plan));
        }
        assert!(!backend_response_matches(b"HTTP/1.0 200 OK\r\n\r\n<html>", &plan));
        let mut secret = plan.clone(); secret["env"]["registration_token"] = serde_json::json!("forbidden");
        assert!(parse_startup_plan(&serde_json::to_vec(&secret).unwrap()).is_err());
        let legacy = serde_json::json!({"identity":{"runtime_mode":"legacy"}});
        assert!(backend_response_matches(b"HTTP/1.0 200 OK\r\n\r\n<html>", &legacy));
    }

    #[test]
    fn url_opener_accepts_only_web_urls() {
        assert_eq!(
            url_opener_args("https://github.com/a/b").unwrap(),
            vec!["https://github.com/a/b".to_owned()]
        );
        assert!(url_opener_args("file:///etc/passwd").is_err());
        assert!(url_opener_args("x-apple.systempreferences:").is_err());
        assert!(url_opener_args("https://a.example/ b").is_err());
        assert!(url_opener_args("").is_err());
    }

    #[test]
    fn reveal_opener_reveals_files_and_opens_directories() {
        let dir = std::env::temp_dir().join(format!("orrery-reveal-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("note.md");
        std::fs::write(&file, "x").unwrap();

        let (kind, args) = reveal_opener_args(dir.to_str().unwrap(), None).unwrap();
        assert_eq!(kind, "dir");
        assert_eq!(args, vec![dir.to_string_lossy().into_owned()]);

        let (kind, args) = reveal_opener_args(file.to_str().unwrap(), None).unwrap();
        assert_eq!(kind, "file");
        assert_eq!(args, vec!["-R".to_owned(), file.to_string_lossy().into_owned()]);

        let html = dir.join("demo.HTML");
        std::fs::write(&html, "<!doctype html>").unwrap();
        let (kind, args) = reveal_opener_args(html.to_str().unwrap(), None).unwrap();
        assert_eq!(kind, "html");
        assert_eq!(args, vec![html.to_string_lossy().into_owned()]);

        let (kind, _) = reveal_opener_args("~/note.md", Some(&dir)).unwrap();
        assert_eq!(kind, "file");

        assert!(reveal_opener_args("relative/path", None).is_err());
        assert!(reveal_opener_args("/definitely/not/here", None).is_err());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    #[cfg(unix)]
    fn reveal_opener_never_opens_a_bundle_or_a_link() {
        let dir = std::env::temp_dir().join(format!("orrery-bundle-{}", std::process::id()));
        let app = dir.join("Report.app");
        let odd = dir.join("Odd Name");
        std::fs::create_dir_all(app.join("Contents")).unwrap();
        std::fs::create_dir_all(odd.join("Contents")).unwrap();
        std::fs::write(odd.join("Contents/Info.plist"), "x").unwrap();
        let plain = dir.join("plain");
        std::fs::create_dir_all(&plain).unwrap();
        let link = dir.join("link-to-plain");
        std::os::unix::fs::symlink(&plain, &link).unwrap();
        let app_link = dir.join("link-to-app");
        std::os::unix::fs::symlink(&app, &app_link).unwrap();

        for target in [&app, &odd, &link, &app_link] {
            let (kind, args) = reveal_opener_args(target.to_str().unwrap(), None).unwrap();
            assert_eq!(kind, "bundle", "{target:?}");
            assert_eq!(args[0], "-R", "{target:?} would be opened");
        }
        let (kind, args) = reveal_opener_args(plain.to_str().unwrap(), None).unwrap();
        assert_eq!((kind.as_str(), args.len()), ("dir", 1));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn expands_tilde_from_the_supplied_home() {
        let home = Path::new("/tmp/orrery-home");
        assert_eq!(
            expand_user_path("~/.local/bin/python", Some(home)),
            Some(home.join(".local/bin/python"))
        );
    }

    #[test]
    fn ignores_empty_and_non_string_config_values() {
        let config = HashMap::from([
            (
                "empty".to_owned(),
                serde_json::Value::String("  ".to_owned()),
            ),
            ("number".to_owned(), serde_json::Value::from(7)),
        ]);
        let home = Path::new("/tmp/orrery-home");
        assert_eq!(config_path(&config, "empty", Some(home)), None);
        assert_eq!(config_path(&config, "number", Some(home)), None);
        assert_eq!(config_path(&config, "missing", Some(home)), None);
    }

    #[test]
    fn pane_window_labels_are_valid_and_scoped_to_the_backend() {
        let cockpit = Url::parse("http://127.0.0.1:8791/cockpit.html").unwrap();
        let label = pane_window_label(&cockpit, "Coral Curie/日本");
        assert!(label.starts_with(PANE_WINDOW_PREFIX));
        assert!(label[PANE_WINDOW_PREFIX.len()..]
            .chars()
            .all(|ch| ch.is_ascii_hexdigit()));
        assert_ne!(pane_window_label(&cockpit, "a_b"), pane_window_label(&cockpit, "a-b"));

        // The pane window's own address resolves to the same label.
        let pane = pane_window_url(&cockpit, "Coral Curie/日本").unwrap();
        assert_eq!(pane_window_label(&pane, "Coral Curie/日本"), label);

        // Same session name on another backend: a different window.
        let other_ws = Url::parse("http://127.0.0.1:8791/cockpit.html?ws=ws://127.0.0.1:9/ws").unwrap();
        let other_port = Url::parse("http://127.0.0.1:8797/cockpit.html").unwrap();
        assert_ne!(pane_window_label(&other_ws, "Coral Curie/日本"), label);
        assert_ne!(pane_window_label(&other_port, "Coral Curie/日本"), label);
        let other_pane = pane_window_url(&other_ws, "Coral Curie/日本").unwrap();
        assert_eq!(
            pane_window_label(&other_pane, "Coral Curie/日本"),
            pane_window_label(&other_ws, "Coral Curie/日本")
        );
    }

    #[test]
    fn pane_window_url_keeps_origin_and_ws_only() {
        let origin = Url::parse("http://127.0.0.1:8791/cockpit.html?ws=ws://127.0.0.1:9/ws&x=1#top").unwrap();
        let url = pane_window_url(&origin, "Coral Curie&x").unwrap();
        assert_eq!(url.host_str(), Some("127.0.0.1"));
        assert_eq!(url.port(), Some(8791));
        assert_eq!(url.path(), "/cockpit.html");
        assert_eq!(url.fragment(), None);
        let pairs: Vec<(String, String)> = url
            .query_pairs()
            .map(|(key, value)| (key.into_owned(), value.into_owned()))
            .collect();
        assert_eq!(
            pairs,
            vec![
                ("solo".to_owned(), "1".to_owned()),
                ("session".to_owned(), "Coral Curie&x".to_owned()),
                ("ws".to_owned(), "ws://127.0.0.1:9/ws".to_owned()),
            ]
        );
        assert!(pane_window_url(&Url::parse("https://example.com/cockpit.html").unwrap(), "a").is_err());
        assert!(pane_window_url(&Url::parse("tauri://localhost/index.html").unwrap(), "a").is_err());
    }

    #[test]
    fn tour_window_url_carries_only_the_tour_and_ws() {
        let origin = Url::parse("http://127.0.0.1:8791/cockpit.html?ws=ws://127.0.0.1:9/ws&solo=1&session=x#top").unwrap();
        let url = tour_window_url(&origin, "first-flight").unwrap();
        assert_eq!(url.path(), "/tour.html");
        assert_eq!(url.fragment(), None);
        let pairs: Vec<(String, String)> = url
            .query_pairs()
            .map(|(key, value)| (key.into_owned(), value.into_owned()))
            .collect();
        assert_eq!(
            pairs,
            vec![
                ("tour".to_owned(), "first-flight".to_owned()),
                ("ws".to_owned(), "ws://127.0.0.1:9/ws".to_owned()),
            ]
        );
        assert!(tour_window_url(&origin, "").is_err());
        assert!(tour_window_url(&origin, "a&solo=1").is_err());
        assert!(tour_window_url(&origin, &"x".repeat(65)).is_err());
        assert!(tour_window_url(&Url::parse("https://example.com/cockpit.html").unwrap(), "full-tour").is_err());
    }

    #[test]
    fn tour_window_labels_never_meet_a_pane_label() {
        let origin = Url::parse("http://127.0.0.1:8791/cockpit.html").unwrap();
        let tour = pane_window_label(&origin, &tour_window_key("first-flight"));
        assert!(tour.starts_with(PANE_WINDOW_PREFIX));
        // A session literally named like the tour key is refused, so it cannot share the label.
        assert!(!pane_session_ok(&tour_window_key("first-flight")));
        assert_ne!(tour, pane_window_label(&origin, "first-flight"));
        assert_ne!(tour, pane_window_label(&origin, &tour_window_key("full-tour")));
    }

    #[test]
    fn pane_session_names_are_bounded() {
        assert!(pane_session_ok("CoralCurie"));
        assert!(!pane_session_ok(""));
        assert!(!pane_session_ok("bad\nname"));
        assert!(!pane_session_ok(&"x".repeat(201)));
    }

    #[test]
    fn validates_native_theme_preferences() {
        assert_eq!(native_theme("dark"), Ok(Some(Theme::Dark)));
        assert_eq!(native_theme("light"), Ok(Some(Theme::Light)));
        assert_eq!(native_theme("system"), Ok(None));
        assert!(native_theme("sepia").is_err());
    }
}
