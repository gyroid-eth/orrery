//! Windows desktop sticker windows and the Tauri command surface.
//!
//! The pure request/lifecycle/geometry rules live in `sticker_model.rs`.
//! Native Win32 work is in `sticker_win32.rs`, which also compiles a small
//! stub on non-Windows so this module can be checked on Linux.

use std::collections::HashMap;
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

use serde_json::{json, Value};
use tauri::{
    webview::PageLoadEvent, AppHandle, Emitter, Manager, Url, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, WindowEvent,
};

use crate::sticker_model::{
    effective_demo_for_show, monitor_for, normalize_demo, validate_request, BeginShow,
    CloseOutcome, Monitor, Rect, RegionRect, ResizeOutcome, StickerStore,
};
use crate::sticker_win32::{self, Display, LogicalRect, RegionShape};

const EVENT_SHOWN: &str = "orrery://sticker-shown";
const EVENT_REPLY: &str = "orrery://sticker-reply";
const EVENT_CLOSED: &str = "orrery://sticker-closed";
const EVENT_READER: &str = "orrery://sticker-reader";

const SHOW_TIMEOUT: Duration = Duration::from_millis(2700);
const REPLY_TIMEOUT: Duration = Duration::from_secs(30);

const REPLY_STATUSES: &[&str] = &[
    "accepted", "refused", "changed", "approval", "unknown", "unavailable", "cutover",
    "invalid", "busy",
];

#[derive(Clone)]
pub struct StickerWinState {
    inner: Arc<StickerWinInner>,
}

struct StickerWinInner {
    store: Mutex<StickerStore>,
    // (window label, item id) -> sender resolved by `sticker_reply_result`.
    pending_replies: Mutex<HashMap<(String, String), mpsc::Sender<String>>>,
    // window label -> sender resolved by the first visible `sticker_resize`.
    pending_shows: Mutex<HashMap<String, mpsc::Sender<Value>>>,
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

fn finish_session(app: &AppHandle, label: &str, reason: &str, close_window: bool) -> Option<String> {
    let state = state_of(app);
    let request_id = {
        let mut store = lock(&state.inner.store).ok()?;
        store.finish(label, reason)?
    };
    clear_pending(&state, label, None);
    emit_closed(app, &request_id, reason);
    if close_window {
        if let Some(window) = app.get_webview_window(label) {
            let _ = window.close();
        }
    }
    Some(request_id)
}

fn discard_session(app: &AppHandle, label: &str) {
    let state = state_of(app);
    if let Ok(mut store) = state.inner.store.lock() {
        let _ = store.finish(label, "display_failed");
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

/// Windows 11 draws a thin frame border around top-level windows even when
/// they are undecorated and clipped by SetWindowRgn. The stickers must show
/// only their rounded cards, so ask DWM not to paint that border. Older Windows
/// versions simply reject the attribute.
#[cfg(windows)]
fn remove_dwm_border(window: &WebviewWindow) {
    use windows::Win32::Foundation::HWND;
    use windows::Win32::Graphics::Dwm::{
        DwmSetWindowAttribute, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE,
    };
    let Ok(raw) = window.hwnd() else {
        return;
    };
    let hwnd = HWND(raw.0 as _);
    let color = DWMWA_COLOR_NONE;
    unsafe {
        let _ = DwmSetWindowAttribute(
            hwnd,
            DWMWA_BORDER_COLOR,
            &color as *const _ as *const core::ffi::c_void,
            core::mem::size_of_val(&color) as u32,
        );
    }
}

#[cfg(not(windows))]
fn remove_dwm_border(_window: &WebviewWindow) {}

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
                let render_state = page_state
                    .inner
                    .store
                    .lock()
                    .ok()
                    .and_then(|store| store.session(&page_label).map(|session| session.render_state()))
                    .unwrap_or(Value::Null);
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
    remove_dwm_border(&window);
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
            let _ = finish_session(&event_app, &event_label, "closed", false);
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
) -> Result<Value, String> {
    let origin = main_cockpit_origin(&window)?;
    let page_url = sticker_page_url(&origin)?;
    let mut parsed = validate_request(&request)?;
    let request_id = parsed.request_id.clone();
    let title = parsed
        .title
        .as_deref()
        .filter(|title| !title.trim().is_empty())
        .unwrap_or("ORRERY")
        .to_owned();
    let monitors = model_monitors(&app);
    let state = state_of(&app);
    let effective_demo = {
        let mut latest = lock(&state.inner.latest_demo)?;
        let effective = effective_demo_for_show(parsed.demo.as_ref(), latest.as_ref());
        if let Some(demo) = parsed.demo.as_ref() {
            *latest = Some(demo.clone());
        }
        effective
    };
    parsed.demo = effective_demo;
    let (label, bounds) = {
        let mut store = lock(&state.inner.store)?;
        match store.begin_show(parsed, page_url.clone(), &monitors)? {
            BeginShow::Created { label, bounds } => (label, bounds),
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
    lock(&state.inner.pending_shows)?.insert(label.clone(), shown_tx);

    if let Err(error) = build_sticker_window(&app, &state, &label, &page_url, &title, bounds) {
        discard_session(&app, &label);
        return Ok(json!({
            "requestId": request_id,
            "status": "display_failed",
            "error": error,
        }));
    }

    let waited = tauri::async_runtime::spawn_blocking(move || shown_rx.recv_timeout(SHOW_TIMEOUT))
        .await;
    match waited {
        Ok(Ok(ack)) => Ok(ack),
        _ => {
            discard_session(&app, &label);
            Ok(json!({
                "requestId": request_id,
                "status": "display_failed",
                "error": "sticker window did not become visible",
            }))
        }
    }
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
    let label = {
        let store = lock(&state.inner.store)?;
        store
            .label_for_request(&request_id)
            .ok_or_else(|| "no sticker stack for this request".to_owned())?
    };
    let sender = {
        let mut pending = lock(&state.inner.pending_replies)?;
        pending
            .remove(&(label, id))
            .ok_or_else(|| "no pending sticker reply".to_owned())?
    };
    sender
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
        "id": id,
        "text": attempt.text,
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
    let outcome = {
        let mut store = lock(&state.inner.store)?;
        store.close(&label, id.as_deref())
    };
    match outcome {
        CloseOutcome::Finished { request_id, reason } => {
            clear_pending(&state, &label, None);
            emit_closed(&app, &request_id, &reason);
            if let Some(window) = app.get_webview_window(&label) {
                let _ = window.close();
            }
            Ok(())
        }
        CloseOutcome::Removed { .. } => {
            if let Some(id) = id.as_deref() {
                clear_pending(&state, &label, Some(id));
            }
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

    if initial {
        window.show().map_err(|error| error.to_string())?;
        sticker_win32::show_noactivate(&window)?;
        remove_dwm_border(&window);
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
            let ids: Vec<String> = session.items.iter().map(|item| item.id.clone()).collect();
            let ack = json!({
                "requestId": session.request_id,
                "status": "shown",
                "ids": ids,
                "windowLabel": label,
            });
            store.mark_shown(&label);
            ack
        };
        let waiter = lock(&state.inner.pending_shows)?.remove(&label);
        if let Some(waiter) = waiter {
            let _ = waiter.send(ack.clone());
        } else {
            // No waiter means the show already timed out. Do not report a
            // window that was closed underneath us as shown.
            if app.get_webview_window(&label).is_none() {
                return Err("sticker window closed before it became visible".to_owned());
            }
        }
        let _ = app.emit_to("main", EVENT_SHOWN, ack);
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
    let demo_active = demo.get("active").and_then(Value::as_bool).unwrap_or(false);
    let labels: Vec<(String, String)> = {
        let mut store = lock(&state.inner.store)?;
        let labels: Vec<(String, String)> = store
            .sessions()
            .map(|session| (session.label.clone(), session.title.clone()))
            .collect();
        for (label, _) in &labels {
            store.set_demo(label, demo.clone());
        }
        labels
    };
    let script = format!("window.OrreryStickers && window.OrreryStickers.applyDemo({demo});");
    for (label, title) in &labels {
        if let Some(sticker) = app.get_webview_window(label) {
            let _ = sticker.set_title(if demo_active { "ORRERY" } else { title });
            let _ = sticker.eval(&script);
        }
    }
    Ok(labels.len())
}

#[tauri::command]
pub async fn sticker_registration_token(
    app: AppHandle,
    window: WebviewWindow,
) -> Result<Option<Value>, String> {
    let _ = main_cockpit_origin(&window)?;
    let _ = &app;
    #[cfg(windows)]
    {
        crate::windows_backend::sticker_registration_token().await
    }
    #[cfg(not(windows))]
    {
        Ok(None)
    }
}
