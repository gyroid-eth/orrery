// The cockpit is served by the backend over http, which Tauri treats as a
// remote origin. Without an app manifest no app command is allowed from there
// ("Command ... not allowed by ACL"), and the cockpit silently fell back to the
// backend for every app-side reader (2026-09-25). Declaring the commands
// generates allow-<command> permissions that the capabilities grant.
fn main() {
    const BASE_COMMANDS: &[&str] = &[
        "retry_backend",
        "check_backend_version",
        "restart_cockpit_backend",
        "active_hotkey",
        "clipboard_file_paths",
        "pick_attachment_paths",
        "open_external_url",
        "reveal_local_path",
        "set_native_color_theme",
        "open_pane_window",
        "focus_pane_window",
        "close_pane_window",
        "open_tour_window",
        "close_tour_window",
        "tour_window_exists",
        "sticker_registration_token",
        "sticker_sync",
        "sticker_answer",
        "sticker_show",
    ];
    const WINDOWS_COMMANDS: &[&str] = &[
        "retry_backend",
        "check_backend_version",
        "restart_cockpit_backend",
        "active_hotkey",
        "clipboard_file_paths",
        "pick_attachment_paths",
        "open_external_url",
        "reveal_local_path",
        "set_native_color_theme",
        "open_pane_window",
        "focus_pane_window",
        "close_pane_window",
        "open_tour_window",
        "close_tour_window",
        "tour_window_exists",
        "sticker_probe",
        "sticker_sync",
        "sticker_peer_ready",
        "sticker_show",
        "sticker_reply_result",
        "sticker_registration_token",
        "sticker_reply",
        "sticker_close",
        "sticker_open_reader",
        "sticker_resize",
        "sticker_ui",
        "sticker_demo",
    ];
    let commands: &'static [&'static str] = if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        WINDOWS_COMMANDS
    } else {
        BASE_COMMANDS
    };
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(commands)),
    )
    .expect("failed to run tauri-build");
}
