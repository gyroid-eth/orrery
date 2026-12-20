//! Windows desktop sticker windows and the Tauri command surface.
//!
//! The pure request/lifecycle/geometry rules live in `sticker_model.rs`.
//! Native Win32 work is in `sticker_win32.rs`, which also compiles a small
//! stub on non-Windows so this module can be checked on Linux.

use std::collections::HashMap;
use std::sync::{mpsc, Arc, Mutex, Once};
use std::time::Duration;

use serde_json::{json, Value};
use tauri::{
    webview::PageLoadEvent, AppHandle, Emitter, Manager, Url, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, WindowEvent,
};

use crate::sticker_model::{
    effective_demo_for_show, monitor_for, normalize_demo, validate_request,
    window_title_for_show, BeginShow, CloseOutcome, Monitor, Rect, RegionRect, ResizeOutcome,
    ShowRequest, StickerStore,
};
use crate::sticker_pending;
use crate::sticker_win32::{self, Display, LogicalRect, RegionShape};

const EVENT_SHOWN: &str = "orrery://sticker-shown";
const EVENT_REPLY: &str = "orrery://sticker-reply";
const EVENT_CLOSED: &str = "orrery://sticker-closed";
const EVENT_READER: &str = "orrery://sticker-reader";

const SHOW_TIMEOUT: Duration = Duration::from_millis(2700);
const REPLY_TIMEOUT: Duration = Duration::from_secs(30);

const REPLY_STATUSES: &[&str] = &[
    "accepted", "refused", "changed", "approval", "unknown", "unavailable", "cutover",
    "invalid", "busy", "screen-changed-before-key",
];

#[derive(Clone)]
pub struct StickerWinState {
    inner: Arc<StickerWinInner>,
}

struct StickerWinInner {
    store: Mutex<StickerStore>,
    // (window label, item id) -> sender resolved by `sticker_reply_result`.
    pending_replies: Mutex<HashMap<(String, String), mpsc::Sender<String>>>,
    // Serialize creation and append until the webview acknowledges layout.
    show_gate: Mutex<()>,
    restore: Once,
    legacy: Mutex<Option<(Vec<Value>, mpsc::Sender<Value>)>>,
    deferred: Mutex<HashMap<String, ShowRequest>>,
    receipts: Mutex<Vec<Value>>,
    pending_shows: Mutex<HashMap<String, (String, mpsc::Sender<Value>)>>,
    // Shared latest Demo mask. A page that was still loading while Demo was
    // toggled reads this at load completion instead of a stale snapshot.
    latest_demo: Mutex<Option<Value>>,
}

impl StickerWinState {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(StickerWinInner {
                store: Mutex::new(StickerStore::new()),
                pending_replies: Mutex::new(HashMap::new()),
                show_gate: Mutex::new(()),
                restore: Once::new(),
                legacy: Mutex::new(None),
                deferred: Mutex::new(HashMap::new()),
                receipts: Mutex::new(Vec::new()),
                pending_shows: Mutex::new(HashMap::new()),
                latest_demo: Mutex::new(None),
            }),
        }
    }
}

impl Default for StickerWinState {
    fn default() -> Self {
        Self::new()
    }
}

// Pre-sync snapshots contain a display nonce, not the Mail request ID.
// Only the local composer route identifies the sender across restarts.
fn legacy_probe(request: &ShowRequest) -> Option<Value> {
    let [item] = request.items.as_slice() else { return None };
    if request.sync.is_some() || request.verified_peer || item.forwarded_from.is_some()
        || item.event_id.as_deref() != Some("sticker:moment:v1") {
        return None;
    }
    let route: Vec<Value> = serde_json::from_str(request.reply_route.as_deref()?).ok()?;
    let sender = route.get(2)?.as_u64()?;
    if !(1..=9_007_199_254_740_991).contains(&sender) {
        return None;
    }
    Some(json!({"name": request.agent.as_ref()?, "instance": route.get(1)?.as_str()?,
                "sender": sender, "received": item.event_time.as_ref()?}))
}

fn restore_legacy(request: &ShowRequest, closed: Option<&Value>) -> bool {
    let Some(probe) = legacy_probe(request) else { return true };
    !closed.and_then(Value::as_array).is_some_and(|items| items.contains(&probe))
}

#[cfg(test)]
mod legacy_restore_tests {
    use super::*;

    #[test]
    fn legacy_restore_only_skips_confirmed_local_cards() {
        let mut request = validate_request(&json!({
            "requestId":"s123","agent":"BlueOak","replyReady":true,
            "replyRoute":json!(["BlueOak","instance",42,1,"codex","%1","$1",1]).to_string(),
            "items":[{"id":"s123","text":"Question","eventID":"sticker:moment:v1",
                      "eventTime":"2026-12-18T01:28:32.057Z"}]
        })).unwrap();
        let probe = legacy_probe(&request).unwrap();
        assert_eq!(probe, json!({"name":"BlueOak","instance":"instance","sender":42,
                                 "received":"2026-12-18T01:28:32.057Z"}));
        assert!(restore_legacy(&request, None));
        assert!(restore_legacy(&request, Some(&json!([]))));
        assert!(!restore_legacy(&request, Some(&json!([probe]))));
        request.verified_peer = true;
        assert!(restore_legacy(&request, Some(&json!([probe]))));
        request.verified_peer = false;
        request.reply_route = None;
        assert!(restore_legacy(&request, Some(&json!([probe]))));
    }
}

fn state_of(app: &AppHandle) -> StickerWinState {
    app.state::<StickerWinState>().inner().clone()
}

fn lock<T>(mutex: &Mutex<T>) -> Result<std::sync::MutexGuard<'_, T>, String> {
    mutex
        .lock()
        .map_err(|_| "sticker state is unavailable".to_owned())
}

fn main_cockpit_origin(window: &WebviewWindow) -> Result<Url, String> {
    if window.label() != "main" {
        return Err("sticker requests are only accepted from the cockpit".to_owned());
    }
    let url = window.url().map_err(|error| error.to_string())?;
    if url.scheme() != "http"
        || !matches!(url.host_str(), Some("127.0.0.1" | "localhost"))
        || url.path() != "/cockpit.html"
    {
        return Err("sticker requests are only accepted from the local cockpit".to_owned());
    }
    Ok(url)
}

fn sticker_page_url(origin: &Url) -> Result<String, String> {
    let mut page = origin.clone();
    page.set_path("/sticker-win/index.html");
    page.set_query(None);
    page.set_fragment(None);
    Ok(page.to_string())
}

/// The caller must be one of our sticker windows, still managed by the store,
/// and still showing the sticker page from the cockpit's origin.
fn validate_sticker_window(
    state: &StickerWinState,
    window: &WebviewWindow,
) -> Result<String, String> {
    let label = window.label().to_owned();
    if !label.starts_with("sticker-") {
        return Err("not a sticker window".to_owned());
    }
    let url = window.url().map_err(|error| error.to_string())?;
    let store = lock(&state.inner.store)?;
    let session = store
        .session(&label)
        .ok_or_else(|| "sticker window is no longer active".to_owned())?;
    if url.as_str() != session.url {
        return Err("sticker window loaded an unexpected page".to_owned());
    }
    Ok(label)
}

fn model_monitors(app: &AppHandle) -> Vec<Monitor> {
    let displays: Vec<Display> = sticker_win32::displays(app);
    let mut monitors: Vec<Monitor> = displays
        .into_iter()
        .map(|display| Monitor {
            x: display.x,
            y: display.y,
            width: display.width,
            height: display.height,
            work: Rect {
                x: display.work_x,
                y: display.work_y,
                width: display.work_width,
                height: display.work_height,
            },
            scale: display.scale,
            primary: display.primary,
        })
        .collect();
    if monitors.is_empty() {
        monitors.push(Monitor {
            x: 0.0,
            y: 0.0,
            width: 1920.0,
            height: 1080.0,
            work: Rect {
                x: 0.0,
                y: 0.0,
                width: 1920.0,
                height: 1040.0,
            },
            scale: 1.0,
            primary: true,
        });
    }
    monitors
}

fn logical_rect(bounds: Rect) -> LogicalRect {
    LogicalRect {
        x: bounds.x,
        y: bounds.y,
        width: bounds.width,
        height: bounds.height,
    }
}

fn region_shapes(rects: &[RegionRect]) -> Vec<RegionShape> {
    rects
        .iter()
        .map(|rect| RegionShape {
            x: rect.x,
            y: rect.y,
            width: rect.width,
            height: rect.height,
            radius: rect.radius,
        })
        .collect()
}

fn emit_closed(app: &AppHandle, request_id: &str, reason: &str) {
    let payload = json!({
        "requestId": request_id,
        "id": request_id,
        "reason": reason,
    });
    let _ = app.emit_to("main", EVENT_CLOSED, payload);
}

fn clear_pending(state: &StickerWinState, label: &str, item: Option<&str>) {
    if let Ok(mut replies) = state.inner.pending_replies.lock() {
        match item {
            Some(id) => {
                replies.remove(&(label.to_owned(), id.to_owned()));
            }
            None => {
                replies.retain(|(window_label, _), _| window_label != label);
            }
        }
    }
    if item.is_none() {
        if let Ok(mut shows) = state.inner.pending_shows.lock() {
            shows.remove(label);
        }
    }
}

fn finish_session(app: &AppHandle, label: &str, reason: &str) {
    let state = state_of(app);
    let Ok(mut store) = state.inner.store.lock() else { return };
    let requests = store.finish(label);
    drop(store);
    clear_pending(&state, label, None);
    for request in requests {
        emit_closed(app, &request, reason);
    }
}

fn discard_session(app: &AppHandle, label: &str) {
    let state = state_of(app);
    if let Ok(mut store) = state.inner.store.lock() {
        let _ = store.finish(label);
    }
    clear_pending(&state, label, None);
    if let Some(window) = app.get_webview_window(label) {
        let _ = window.close();
    }
}

/// Display, scale, resolution, lock or sleep changes must not remove a
/// sticker. Move every visible stack back into the nearest current work area
/// (and re-apply its physical bounds for the new scale).
fn reflow_all_stickers(app: &AppHandle) {
    let monitors = model_monitors(app);
    let state = state_of(app);
    let updates = {
        let Ok(mut store) = state.inner.store.lock() else {
            return;
        };
        store.refit_all(&monitors)
    };
    for (label, bounds, rects) in updates {
        let Some(window) = app.get_webview_window(&label) else {
            continue;
        };
        if sticker_win32::set_bounds(&window, logical_rect(bounds)).is_err() {
            continue;
        }
        let shapes = region_shapes(&rects);
        let _ = sticker_win32::set_region(&window, &shapes);
        // Ask the page to re-measure with the new DPR/scale so the next
        // resize command updates the logical bounds and region.
        let _ = window.eval(
            "window.OrreryStickers && window.OrreryStickers.reemitLayout && window.OrreryStickers.reemitLayout();",
        );
    }
}

fn build_sticker_window(
    app: &AppHandle,
    state: &StickerWinState,
    label: &str,
    url: &str,
    title: &str,
    bounds: Rect,
) -> Result<WebviewWindow, String> {
    let parsed = Url::parse(url).map_err(|error| format!("invalid sticker URL: {error}"))?;
    let page_state = state.clone();
    let page_label = label.to_owned();
    let builder = WebviewWindowBuilder::new(app, label, WebviewUrl::External(parsed))
        .on_page_load(move |window, payload| {
            if matches!(payload.event(), PageLoadEvent::Finished) {
                // Read the current state at load completion, not a snapshot
                // taken at creation: Demo may have been toggled meanwhile.
                // The shared latest Demo mask always wins over the session's
                // creation-time mask.
                let mut render_state = page_state
                    .inner
                    .store
                    .lock()
                    .ok()
                    .and_then(|store| store.session(&page_label).map(|session| session.render_state()))
                    .unwrap_or(Value::Null);
                if let Some(demo) = page_state
                    .inner
                    .latest_demo
                    .lock()
                    .ok()
                    .and_then(|latest| latest.clone())
                {
                    if render_state.is_object() {
                        render_state["demo"] = demo;
                    }
                }
                // The sticker page binds Tauri itself when __TAURI__.core exists.
                // Render once after its scripts are loaded; the initial layout
                // then sends `resize{initial:true}` back to Rust.
                let script = format!(
                    "if (window.OrreryStickers) {{ window.OrreryStickers.configure({{ servedByBackend: true, platform: 'windows' }}); window.OrreryStickers.render({render_state}); }}"
                );
                let _ = window.eval(&script);
            }
        })
        .title(title)
        .inner_size(bounds.width, bounds.height)
        .decorations(false)
        .resizable(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .focused(false)
        .shadow(false)
        .transparent(true)
        .visible(false);
    let window = builder
        .build()
        .map_err(|error| format!("could not create sticker window: {error}"))?;
    sticker_win32::prepare_window(&window)?;
    sticker_win32::set_bounds(&window, logical_rect(bounds))?;
    let initial_region = [RegionShape {
        x: 0.0,
        y: 0.0,
        width: bounds.width,
        height: bounds.height,
        radius: 15.0,
    }];
    let _ = sticker_win32::set_region(&window, &initial_region);

    let watcher_app = app.clone();
    let watcher_label = label.to_owned();
    if let Err(error) = sticker_win32::watch_display_changes(
        &window,
        Box::new(move || {
            let app = watcher_app.clone();
            let label = watcher_label.clone();
            // The Win32 callback runs inside the window procedure. Reflow
            // off that call stack. `label` is kept for the thread name only.
            let _ = std::thread::Builder::new()
                .name(format!("sticker-layout-{label}"))
                .spawn(move || reflow_all_stickers(&app));
        }),
    ) {
        eprintln!("sticker layout watcher unavailable: {error}");
    }

    let event_window = window.clone();
    let event_app = app.clone();
    let event_label = label.to_owned();
    window.on_window_event(move |event| match event {
        WindowEvent::Focused(false) => {
            let _ = sticker_win32::rearm_noactivate(&event_window);
        }
        WindowEvent::ScaleFactorChanged { .. } => {
            let app = event_app.clone();
            let _ = std::thread::Builder::new()
                .name("sticker-scale".into())
                .spawn(move || reflow_all_stickers(&app));
        }
        WindowEvent::Destroyed => {
            finish_session(&event_app, &event_label, "closed");
        }
        _ => {}
    });
    Ok(window)
}

#[tauri::command]
pub async fn sticker_show(
    app: AppHandle,
    window: WebviewWindow,
    request: Value,
    original: Option<Value>,
) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let parsed = validate_request(&request)?;
        show_request(app, window, parsed, false, original.as_ref())
    })
        .await
        .map_err(|error| error.to_string())?
}

fn refresh_title(state: &StickerWinState, window: &WebviewWindow) {
    let title = state.inner.store.lock().ok().and_then(|store| {
        store.session(window.label()).map(|session| session.window_title())
    });
    if let Some(title) = title {
        let _ = window.set_title(&title);
    }
}

fn pending_dir(app: &AppHandle) -> Result<std::path::PathBuf, String> {
    app.path().app_local_data_dir().map(|path| path.join("pending-stickers-v1"))
        .map_err(|_| "sticker storage unavailable".to_owned())
}

fn show_request(
    app: AppHandle, window: WebviewWindow, mut parsed: ShowRequest,
    restoring: bool, original: Option<&Value>,
) -> Result<Value, String> {
    let state = state_of(&app);
    let _gate = lock(&state.inner.show_gate)?;
    let origin = main_cockpit_origin(&window)?;
    let page_url = sticker_page_url(&origin)?;
    let request_id = parsed.request_id.clone();
    let request_title = parsed.title.clone();
    // The request has no display field. Target the cockpit's current screen,
    // falling back to the primary display when Windows cannot identify it.
    let mut monitors = model_monitors(&app);
    if let Ok(Some(current)) = window.current_monitor() {
        let pos = current.position();
        if let Some(target) = monitors.iter().position(|m| {
            (m.x * m.scale).round() as i32 == pos.x && (m.y * m.scale).round() as i32 == pos.y
        }) {
            for (index, monitor) in monitors.iter_mut().enumerate() {
                monitor.primary = index == target;
            }
        }
    }
    let effective_demo = {
        let mut latest = lock(&state.inner.latest_demo)?;
        let effective = effective_demo_for_show(parsed.demo.as_ref(), latest.as_ref());
        if let Some(demo) = parsed.demo.as_ref() {
            *latest = Some(demo.clone());
        }
        effective
    };
    let title = window_title_for_show(request_title.as_deref(), effective_demo.as_ref());
    parsed.demo = effective_demo;
    let mut saved = None;
    let (label, bounds, batch) = {
        let mut store = lock(&state.inner.store)?;
        let outcome = store.begin_show(parsed.clone(), page_url.clone(), &monitors)?;
        if !restoring && !matches!(&outcome, BeginShow::Duplicate { .. }) {
            // Persist before the card can be dismissed. Storage failures must
            // not prevent a new question from reaching the desktop.
            saved = pending_dir(&app).ok().filter(|dir| {
                crate::windows_backend::sticker_scope().is_some_and(|scope|
                    sticker_pending::save(dir, &scope, &parsed, original).is_ok())
            });
            if saved.is_none() {
                eprintln!("Could not save pending sticker");
            }
        }
        match outcome {
            BeginShow::Created { label, bounds } => (label, bounds, None),
            BeginShow::Appended { label } => {
                let session = store.session(&label).ok_or("sticker window closed")?;
                (label, session.bounds, Some(session.render_batch(Some(&request_id))))
            }
            BeginShow::Duplicate { label } => {
                let shown = store.session(&label).map(|session| session.shown).unwrap_or(false);
                return Ok(json!({
                    "requestId": request_id,
                    "status": if shown { "shown" } else { "display_failed" },
                    "duplicate": true,
                    "windowLabel": label,
                    "error": if shown { Value::Null } else { json!("sticker request is already showing") },
                }));
            }
        }
    };

    let (shown_tx, shown_rx) = mpsc::channel();
    lock(&state.inner.pending_shows)?.insert(label.clone(), (request_id.clone(), shown_tx));
    let display = if let Some(batch) = &batch {
        app.get_webview_window(&label)
            .ok_or_else(|| "sticker window closed".to_owned())
            .and_then(|sticker| {
                validate_sticker_window(&state, &sticker)?;
                refresh_title(&state, &sticker);
                sticker.eval(&format!("window.OrreryStickers.append({batch});"))
                    .map_err(|error| error.to_string())
            })
    } else {
        build_sticker_window(&app, &state, &label, &page_url, &title, bounds).map(|_| ())
    };
    let error = match display {
        Err(error) => error,
        Ok(()) => match shown_rx.recv_timeout(SHOW_TIMEOUT) {
            Ok(ack) => return Ok(ack),
            Err(_) => "sticker window did not become visible".to_owned(),
        },
    };
    // A rejected first delivery must not appear for the first time on restart.
    // A failed restore, however, leaves the original record for the next boot.
    if let Some(dir) = saved {
        let _ = sticker_pending::remove(&dir, &request_id);
    }
    if let Some(batch) = batch {
        lock(&state.inner.pending_shows)?.remove(&label);
        let mut store = lock(&state.inner.store)?;
        for item in batch["items"].as_array().into_iter().flatten() {
            if let Some(id) = item["id"].as_str() {
                store.close(&label, Some(id));
                clear_pending(&state, &label, Some(id));
            }
        }
        let empty = store.session(&label).is_none();
        drop(store);
        if let Some(sticker) = app.get_webview_window(&label) {
            if empty {
                let _ = sticker.close();
            } else {
                refresh_title(&state, &sticker);
                let ids = &batch["items"];
                let _ = sticker.eval(&format!(
                    "for (const item of {ids}) window.OrreryStickers.dismissCard(item.id, false);"
                ));
            }
        }
    } else {
        discard_session(&app, &label);
    }
    Ok(json!({"requestId": request_id, "status": "display_failed", "error": error}))
}

#[tauri::command]
pub fn sticker_peer_ready(app: AppHandle, window: WebviewWindow, request_id: String) -> Result<(), String> {
    main_cockpit_origin(&window)?;
    let state = state_of(&app);
    let (label, id) = lock(&state.inner.store)?.enable_peer_reply(&request_id)
        .ok_or("peer sticker no longer available")?;
    let sticker = app.get_webview_window(&label).ok_or("sticker window closed")?;
    validate_sticker_window(&state, &sticker)?;
    sticker.eval(&format!("window.OrreryStickers.enablePeerReply({});", json!(id)))
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub fn sticker_reply_result(
    app: AppHandle,
    window: WebviewWindow,
    request_id: String,
    id: String,
    status: String,
) -> Result<(), String> {
    main_cockpit_origin(&window)?;
    if !REPLY_STATUSES.contains(&status.as_str()) {
        return Err("unknown sticker reply status".to_owned());
    }
    let state = state_of(&app);
    let (label, id) = {
        let store = lock(&state.inner.store)?;
        let label = store.label_for_request(&request_id).ok_or("no sticker stack for this request")?;
        let key = store.session(&label)
            .and_then(|session| session.local_id(&request_id, &id))
            .ok_or("no matching card for this request")?;
        (label, key)
    };
    let sender = lock(&state.inner.pending_replies)?.remove(&(label.clone(), id.clone()));
    if status == "accepted" {
        finish_card(&app, &state, &label, &id, Some("reply"))?;
        // A late acceptance can outlive the original IPC waiter. In that
        // case the remaining stack still needs the visual dismissal.
        if !sender.is_some_and(|tx| tx.send(status).is_ok())
            && lock(&state.inner.store)?.session(&label).is_some()
        {
            if let Some(sticker) = app.get_webview_window(&label) {
                validate_sticker_window(&state, &sticker)?;
                sticker.eval(&format!("window.OrreryStickers.dismissCard({}, false);", json!(id)))
                    .map_err(|e| e.to_string())?;
            }
        }
        return Ok(());
    }
    sender.ok_or("no pending sticker reply")?
        .send(status)
        .map_err(|_| "sticker window is no longer waiting".to_owned())
}

#[tauri::command]
pub async fn sticker_reply(
    app: AppHandle,
    window: WebviewWindow,
    id: String,
    text: String,
) -> Result<String, String> {
    let state = state_of(&app);
    let label = validate_sticker_window(&state, &window)?;
    let attempt = {
        let mut store = lock(&state.inner.store)?;
        match store.begin_reply(&label, &id, &text) {
            Ok(attempt) => attempt,
            Err(status) if REPLY_STATUSES.contains(&status.as_str()) => return Ok(status),
            Err(error) => return Err(error),
        }
    };

    let (tx, rx) = mpsc::channel();
    lock(&state.inner.pending_replies)?.insert((label.clone(), id.clone()), tx);

    let files: Vec<Value> = attempt
        .files
        .iter()
        .map(|file| json!({"path": file.path, "sourceVersion": file.source_version}))
        .collect();
    let payload = json!({
        "requestId": attempt.request_id,
        "id": attempt.original_id,
        "text": attempt.text,
        "route": attempt.reply_route,
        "agent": attempt.agent,
        "question": attempt.question,
        "files": files,
    });
    if let Err(error) = app.emit_to("main", EVENT_REPLY, payload) {
        clear_pending(&state, &label, Some(&id));
        if let Ok(mut store) = state.inner.store.lock() {
            let _ = store.finish_reply(&label, &id, "unavailable");
        }
        return Err(format!("could not deliver sticker reply: {error}"));
    }

    let waited = tauri::async_runtime::spawn_blocking(move || rx.recv_timeout(REPLY_TIMEOUT))
        .await;
    let status = match waited {
        Ok(Ok(status)) => status,
        _ => {
            clear_pending(&state, &label, Some(&id));
            "unknown".to_owned()
        }
    };
    {
        let mut store = lock(&state.inner.store)?;
        let _ = store.finish_reply(&label, &id, &status);
    }
    Ok(status)
}

#[tauri::command]
pub fn sticker_close(
    app: AppHandle,
    window: WebviewWindow,
    id: Option<String>,
) -> Result<(), String> {
    let state = state_of(&app);
    let label = validate_sticker_window(&state, &window)?;
    let id = id.ok_or("missing sticker card")?;
    finish_card(&app, &state, &label, &id, Some("dismiss"))
}

fn operation_id() -> Result<String, String> {
    let guid = windows::core::GUID::new().map_err(|e| e.to_string())?;
    let [a,b,c,d,e,f,g,h] = guid.data4;
    Ok(format!("{:08x}-{:04x}-{:04x}-{a:02x}{b:02x}-{c:02x}{d:02x}{e:02x}{f:02x}{g:02x}{h:02x}",
               guid.data1, guid.data2, guid.data3))
}

fn finish_card(app: &AppHandle, state: &StickerWinState, label: &str, id: &str, action: Option<&str>) -> Result<(), String> {
    let dir = pending_dir(app).ok();
    let (outcome, notify) = {
        let mut store = lock(&state.inner.store)?;
        let sync = store.session(label).and_then(|s| s.sync_for(id)).cloned();
        if let (Some(action), Some(metadata)) = (action, sync) {
            let receipt = json!({"action":action, "sync":metadata.to_string(), "operation_id":operation_id()?});
            let mut receipts = lock(&state.inner.receipts)?;
            let outcome = sticker_pending::finish_with_receipt(
                &mut store, label, id, dir.as_deref(), crate::windows_backend::sticker_scope().as_ref(), &receipt,
            )?;
            receipts.push(receipt);
            (outcome, true)
        } else {
            (sticker_pending::finish(&mut store, label, id, dir.as_deref()), false)
        }
    };
    if notify {
        // Events are only a wake-up. Another webview cannot supply a receipt
        // by emitting an event with its own key or action.
        let _ = app.emit_to("main", EVENT_CLOSED, json!({"reason":"sync"}));
    }
    match outcome {
        CloseOutcome::Finished { request_id, reason } => {
            clear_pending(state, label, None);
            emit_closed(app, &request_id, &reason);
            if let Some(window) = app.get_webview_window(label) {
                let _ = window.close();
            }
            Ok(())
        }
        CloseOutcome::RequestClosed { request_id } => {
            clear_pending(state, label, Some(id));
            if let Some(window) = app.get_webview_window(label) {
                refresh_title(state, &window);
            }
            emit_closed(app, &request_id, "dismissed");
            Ok(())
        }
        CloseOutcome::Removed { .. } => {
            clear_pending(state, label, Some(id));
            Ok(())
        }
        CloseOutcome::UnknownWindow => Err("sticker window is no longer active".to_owned()),
    }
}

#[tauri::command]
pub fn sticker_open_reader(
    app: AppHandle,
    window: WebviewWindow,
    id: String,
) -> Result<bool, String> {
    let state = state_of(&app);
    let label = validate_sticker_window(&state, &window)?;
    let destination = {
        let store = lock(&state.inner.store)?;
        store.destination(&label, &id)
    };
    let Some(destination) = destination else {
        return Ok(false);
    };
    app.emit_to("main", EVENT_READER, destination.to_json())
        .map_err(|error| error.to_string())?;
    Ok(true)
}

#[tauri::command]
pub fn sticker_resize(
    app: AppHandle,
    window: WebviewWindow,
    payload: Value,
) -> Result<Value, String> {
    let state = state_of(&app);
    let label = validate_sticker_window(&state, &window)?;
    let monitors = model_monitors(&app);
    let dpr = payload
        .get("dpr")
        .and_then(Value::as_f64)
        .filter(|value| value.is_finite() && (0.25..=8.0).contains(value));
    let outcome = {
        let mut store = lock(&state.inner.store)?;
        if let Some(dpr) = dpr {
            let os_scale = store
                .session(&label)
                .map(|session| {
                    let bounds = session.bounds;
                    monitor_for(
                        &monitors,
                        bounds.x + bounds.width / 2.0,
                        bounds.y + bounds.height / 2.0,
                    )
                    .map(|monitor| monitor.scale)
                    .unwrap_or(1.0)
                })
                .unwrap_or(1.0)
                .max(0.25);
            store.set_css_scale(&label, dpr / os_scale);
        }
        store.resize(&label, &payload, &monitors)
    };
    let ResizeOutcome::Applied {
        bounds,
        rects,
        initial,
    } = outcome
    else {
        return Err("sticker window is no longer active".to_owned());
    };

    if bounds.width <= 0.0 || bounds.height <= 0.0 {
        return Err("invalid sticker bounds".to_owned());
    }
    sticker_win32::set_bounds(&window, logical_rect(bounds))?;
    let shapes = region_shapes(&rects);
    sticker_win32::set_region(&window, &shapes)?;

    let appended = payload.get("appendedRequest").and_then(Value::as_str);
    if initial || appended.is_some() {
        if initial {
            window.show().map_err(|error| error.to_string())?;
            sticker_win32::show_noactivate(&window)?;
        }
        let visible = window.is_visible().unwrap_or(false);
        let sized = window
            .inner_size()
            .map(|size| size.width > 0 && size.height > 0)
            .unwrap_or(false);
        if !visible || !sized {
            return Err("sticker window did not become visible".to_owned());
        }
        let ack = {
            let mut store = lock(&state.inner.store)?;
            let Some(session) = store.session(&label) else {
                return Err("sticker window is no longer active".to_owned());
            };
            let request = appended.unwrap_or_else(|| session.newest_request());
            let ids = session.ids_for(request);
            if ids.is_empty() {
                return Err("sticker request closed".to_owned());
            }
            let ack = json!({
                "requestId": request,
                "status": "shown",
                "ids": ids,
                "windowLabel": label,
            });
            store.mark_shown(&label);
            ack
        };
        let mut pending = lock(&state.inner.pending_shows)?;
        if pending.get(&label).is_some_and(|(request, _)| ack["requestId"] == request.as_str()) {
            if let Some((_, waiter)) = pending.remove(&label) {
                let _ = waiter.send(ack.clone());
            }
            drop(pending);
            let _ = app.emit_to("main", EVENT_SHOWN, ack);
        }
    }
    Ok(json!({
        "x": bounds.x,
        "y": bounds.y,
        "width": bounds.width,
        "height": bounds.height,
    }))
}

fn payload_bool(payload: &Value, key: &str) -> bool {
    payload.get(key).and_then(Value::as_bool).unwrap_or(false)
}

#[tauri::command]
pub fn sticker_ui(
    app: AppHandle,
    window: WebviewWindow,
    action: String,
    payload: Option<Value>,
) -> Result<Value, String> {
    let state = state_of(&app);
    let label = validate_sticker_window(&state, &window)?;
    let payload = payload.unwrap_or(Value::Null);
    match action.as_str() {
        "focus_reply" => {
            let focused = payload_bool(&payload, "focused");
            sticker_win32::set_reply_focus(&window, focused)?;
            Ok(json!({"focused": focused}))
        }
        "draft_changed" => {
            // Stickers no longer expire, so drafts do not extend a deadline.
            // Accept and ignore the notification for compatibility.
            Ok(json!({"hasDraft": payload_bool(&payload, "hasDraft")}))
        }
        "reorder" => {
            let ids: Vec<String> = serde_json::from_value(payload["ids"].clone())
                .map_err(|error| error.to_string())?;
            let mut store = lock(&state.inner.store)?;
            Ok(json!(store.reorder(&label, &ids)))
        }
        "drag_state" => {
            let kind = payload
                .get("kind")
                .and_then(Value::as_str)
                .unwrap_or("card");
            let dragging = payload_bool(&payload, "dragging");
            if kind == "card" && dragging {
                let monitors = model_monitors(&app);
                let (work, origin, k) = {
                    let mut store = lock(&state.inner.store)?;
                    let k = store.css_scale(&label);
                    let (work, origin) = store
                        .begin_drag(&label, &monitors)
                        .ok_or_else(|| "sticker window has no work area".to_owned())?;
                    (work, origin, k)
                };
                sticker_win32::clear_region(&window)?;
                sticker_win32::set_bounds(
                    &window,
                    LogicalRect {
                        x: work.x,
                        y: work.y,
                        width: work.width,
                        height: work.height,
                    },
                )?;
                // beginDragArea works in CSS px (the same coordinates as the
                // DOM), while `work`/`origin` are OS logical coordinates.
                let info = json!({
                    "x": work.x / k,
                    "y": work.y / k,
                    "width": work.width / k,
                    "height": work.height / k,
                    "windowX": origin.x / k,
                    "windowY": origin.y / k,
                });
                let script = format!(
                    "window.OrreryStickers && window.OrreryStickers.beginDragArea({info});"
                );
                let _ = window.eval(&script);
            } else if kind == "card" && !dragging {
                let mut store = lock(&state.inner.store)?;
                store.end_drag(&label);
            }
            Ok(json!({"dragging": dragging, "kind": kind}))
        }
        "move_window" => {
            let dx = payload
                .get("dx")
                .and_then(Value::as_f64)
                .filter(|value| value.is_finite())
                .unwrap_or(0.0);
            let dy = payload
                .get("dy")
                .and_then(Value::as_f64)
                .filter(|value| value.is_finite())
                .unwrap_or(0.0);
            let monitors = model_monitors(&app);
            let bounds = {
                let mut store = lock(&state.inner.store)?;
                store
                    .move_window(&label, dx, dy, &monitors)
                    .ok_or_else(|| "sticker window is no longer active".to_owned())?
            };
            sticker_win32::set_bounds(&window, logical_rect(bounds))?;
            Ok(json!({"x": bounds.x, "y": bounds.y}))
        }
        "reveal_file" => {
            let id = payload.get("id").and_then(Value::as_str).unwrap_or("");
            let path = {
                let store = lock(&state.inner.store)?;
                store.item_file(&label, id)
            };
            let Some(path) = path else {
                return Ok(json!(false));
            };
            Ok(json!(sticker_win32::reveal_in_explorer(&path).is_ok()))
        }
        "pick_files" => {
            // Attachments are disabled by the delivery side for this release;
            // the paperclip does not emit this event while disabled.
            Ok(json!([]))
        }
        "remove_file" => {
            let id = payload.get("id").and_then(Value::as_str).unwrap_or("");
            let index = payload.get("index").and_then(Value::as_u64).unwrap_or(u64::MAX);
            let mut store = lock(&state.inner.store)?;
            let _ = store.remove_file(&label, id, index as usize);
            Ok(json!(true))
        }
        "copy" => {
            let text = payload.get("text").and_then(Value::as_str).unwrap_or("");
            if text.len() > 32768 {
                return Err("text is too long to copy".to_owned());
            }
            sticker_win32::set_clipboard_text(text)?;
            Ok(json!(true))
        }
        other => Err(format!("unknown sticker action: {other}")),
    }
}

#[tauri::command]
pub fn sticker_demo(app: AppHandle, window: WebviewWindow, demo: Value) -> Result<usize, String> {
    main_cockpit_origin(&window)?;
    let demo = normalize_demo(&demo)?;
    let state = state_of(&app);
    *lock(&state.inner.latest_demo)? = Some(demo.clone());
    let labels: Vec<String> = {
        let mut store = lock(&state.inner.store)?;
        let labels: Vec<String> = store.sessions().map(|session| session.label.clone()).collect();
        for label in &labels {
            store.set_demo(label, demo.clone());
        }
        labels
    };
    let script = format!("window.OrreryStickers && window.OrreryStickers.applyDemo({demo});");
    for label in &labels {
        if let Some(sticker) = app.get_webview_window(label) {
            refresh_title(&state, &sticker);
            let _ = sticker.eval(&script);
        }
    }
    Ok(labels.len())
}

// eval() only queues a script. Keep the route until the view confirms removal,
// including when this is the last card and finish_card will close the window.
fn dismiss_synced_card(card: &WebviewWindow, id: &str) -> bool {
    let (tx, rx) = mpsc::channel();
    let script = format!("{}({})", include_str!("dismiss-synced-card.js"), json!(id));
    card.eval_with_callback(script, move |result| {
        let _ = tx.send(result == "true");
    }).is_ok() && rx.recv_timeout(SHOW_TIMEOUT).unwrap_or(false)
}

// The floating window never receives ledger keys. Only the verified main may
// reconcile the encrypted restart snapshot and the currently visible cards.
#[tauri::command]
pub async fn sticker_sync(
    app: AppHandle, window: WebviewWindow, action: String, key: Option<String>,
) -> Result<Vec<Value>, String> {
    main_cockpit_origin(&window)?;
    tauri::async_runtime::spawn_blocking(move || {
        let state = state_of(&app);
        if action == "legacy" {
            let closed: Value = serde_json::from_str(&key.ok_or("missing result")?)
                .map_err(|_| "invalid legacy result")?;
            if let Some((_, tx)) = lock(&state.inner.legacy)?.take() {
                let _ = tx.send(closed);
            }
            return Ok(Vec::new());
        }
        if action == "receipts" && key.is_none() {
            return Ok(lock(&state.inner.receipts)?.clone());
        }
        if action == "ack" {
            let operation = key.ok_or("missing receipt")?;
            let mut receipts = lock(&state.inner.receipts)?;
            if let Some(index) = receipts.iter().position(|r| r["operation_id"].as_str() == Some(operation.as_str())) {
                sticker_pending::acknowledge(&pending_dir(&app)?, &operation).map_err(|e| e.to_string())?;
                receipts.remove(index);
            }
            return Ok(Vec::new());
        }
        let mut deferred = lock(&state.inner.deferred)?;
        let gate = lock(&state.inner.show_gate)?;
        let visible = if matches!(action.as_str(), "scan" | "close") {
            lock(&state.inner.store)?.synced_cards()
        } else {
            Vec::new()
        };
        if action == "scan" && key.is_none() {
            let mut entries = std::collections::BTreeMap::new();
            for sync in deferred.values().filter_map(|r| r.sync.as_ref())
                .chain(visible.iter().map(|(_, _, sync)| sync)) {
                entries.insert(sync["key"].to_string(), sync.to_string());
            }
            let mut scan: Vec<_> = entries.into_iter()
                .map(|(key, sync)| json!({"key":key,"sync":sync})).collect();
            if let Some((probes, _)) = lock(&state.inner.legacy)?.as_ref() {
                scan.push(json!({"legacy":probes}));
            }
            return Ok(scan);
        }
        let key: Value = serde_json::from_str(&key.ok_or("missing key")?).map_err(|_| "invalid key")?;
        if !crate::sticker_model::valid_sync_key(&key) || !matches!(action.as_str(), "close" | "restore") {
            return Err("invalid sticker action".to_owned());
        }
        let matches: Vec<_> = deferred.iter().filter_map(|(id, r)|
            r.sync.as_ref().filter(|s| s["key"] == key).map(|_| id.clone())).collect();
        if action == "restore" {
            drop(gate);
            for id in matches {
                let request = deferred[&id].clone();
                if show_request(app.clone(), window.clone(), request, true, None).is_ok() {
                    deferred.remove(&id);
                }
            }
        } else {
            let mut outcome = "unmatched";
            for id in matches {
                sticker_pending::remove(&pending_dir(&app)?, &id).map_err(|e| e.to_string())?;
                deferred.remove(&id);
                outcome = "deferred";
            }
            for (label, id, sync) in visible {
                if sync["key"] != key { continue; }
                let card = app.get_webview_window(&label).ok_or("missing sticker window")?;
                validate_sticker_window(&state, &card)?;
                if !dismiss_synced_card(&card, &id) {
                    return Ok(vec![json!({"outcome":"retry"})]);
                }
                finish_card(&app, &state, &label, &id, None)?;
                outcome = "removed";
            }
            return Ok(vec![json!({"outcome":outcome})]);
        }
        Ok(Vec::new())
    }).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn sticker_registration_token(
    app: AppHandle,
    window: WebviewWindow,
) -> Result<Option<Value>, String> {
    let _ = main_cockpit_origin(&window)?;
    // Registration follows Demo sync. Reconnects must not replay cards again.
    let state = state_of(&app);
    if lock(&state.inner.latest_demo)?.is_some() {
        state.inner.restore.call_once(|| {
            // Snapshot the previous run before this main can register for
            // live deliveries. No new card can enter this replay list.
            let Ok(dir) = pending_dir(&app) else { return };
            let Some(scope) = crate::windows_backend::sticker_scope() else { return };
            let saved = sticker_pending::load_receipts(&dir, &scope);
            let resolved: std::collections::HashSet<_> = saved.iter()
                .filter_map(|r| r["sync"].as_str()).map(str::to_owned).collect();
            if let Ok(mut receipts) = state.inner.receipts.lock() {
                receipts.extend(saved);
            }
            let (synced, requests): (Vec<_>, Vec<_>) = sticker_pending::load(&dir, &scope)
                .into_iter().filter(|r| {
                    // A crash after saving the receipt can leave the old card on disk.
                    if r.sync.as_ref().is_some_and(|s| resolved.contains(&s.to_string())) {
                        let _ = sticker_pending::remove(&dir, &r.request_id);
                        return false;
                    }
                    true
                }).partition(|r| r.sync.is_some());
            if let Ok(mut deferred) = state.inner.deferred.lock() {
                deferred.extend(synced.into_iter().map(|r| (r.request_id.clone(), r)));
            }
            let probes: Vec<_> = requests.iter().filter_map(legacy_probe).collect();
            let (tx, rx) = mpsc::channel();
            if !probes.is_empty() {
                if let Ok(mut batch) = state.inner.legacy.lock() {
                    *batch = Some((probes, tx));
                }
            }
            tauri::async_runtime::spawn_blocking(move || {
                // An old cockpit, missing registration or unavailable Mail must
                // never strand the replay. Keep every encrypted file on disk:
                // this lookup cannot prove ownership of a Mail request ID.
                let closed = rx.recv_timeout(Duration::from_secs(6)).ok();
                if let Ok(mut batch) = state_of(&app).inner.legacy.lock() {
                    batch.take();
                }
                for request in requests {
                    if !restore_legacy(&request, closed.as_ref()) { continue; }
                    let _ = show_request(app.clone(), window.clone(), request, true, None);
                }
            });
        });
    }
    #[cfg(windows)]
    {
        crate::windows_backend::sticker_registration_token().await
    }
    #[cfg(not(windows))]
    {
        Ok(None)
    }
}

#[cfg(windows)]
#[tauri::command]
pub async fn sticker_probe(window: WebviewWindow) -> Result<Value, String> {
    main_cockpit_origin(&window)?;
    Ok(match sticker_win32::screen_idle() {
        Some(seconds) => json!({"idle_seconds": seconds}),
        None => json!({"status": "app_offline"}),
    })
}
