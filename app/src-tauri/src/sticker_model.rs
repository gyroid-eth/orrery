//! Pure sticker state, validation and geometry.
//!
//! The window and native code live in `sticker_win.rs`. Everything here is
//! independent of Tauri and Windows so the request, lifecycle and geometry
//! rules can be tested with `cargo test` on Linux.

use std::collections::{HashMap, HashSet};

use serde_json::Value;

pub const MAX_REQUEST_BYTES: usize = 32 * 1024;
pub const MAX_ITEMS: usize = 8;
pub const MIN_WIDTH: f64 = 330.0;
pub const MAX_WIDTH: f64 = 402.0;
pub const HEADER_HEIGHT: f64 = 42.0;
pub const INITIAL_STACK_HEIGHT: f64 = 520.0;
pub const MAX_HEIGHT: f64 = 4096.0;
pub const MAX_FILES: usize = 5;
pub const MAX_REPLY_BYTES: usize = 32768;

const PROVIDERS: &[&str] = &[
    "openai", "codex", "codex-cli", "anthropic", "claude", "claude-code",
    "google", "gemini", "antigravity", "deepseek", "dsh", "dsh-tui",
    "qwen", "alibaba", "glm", "zai", "opencode-go", "thinking-machines", "meta", "mistral", "hermes",
];
const COLORS: &[&str] = &["coral", "blue", "gold", "mint"];

fn bidi_control(ch: char) -> bool {
    matches!(
        ch as u32,
        0x061C | 0x200E | 0x200F | 0x202A..=0x202E | 0x2066..=0x2069
    )
}

fn plain(value: &str, limit: usize) -> bool {
    !value.trim().is_empty()
        && value.chars().count() <= limit
        && value.encode_utf16().count() <= limit * 2
        && !value
            .chars()
            .any(|ch| ch.is_control() || bidi_control(ch))
}

pub fn valid_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 48
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

pub fn valid_request_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 160
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
}

pub fn valid_session(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 32
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

fn valid_provider(value: &str) -> bool {
    PROVIDERS.contains(&value)
}

fn valid_color(value: &str) -> bool {
    COLORS.contains(&value)
}

fn valid_event_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 160
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
}

fn valid_event_time(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() < 20 || bytes.len() > 40 {
        return false;
    }
    let digit = |i: usize| bytes.get(i).is_some_and(|b| b.is_ascii_digit());
    if !(bytes[0..4].iter().all(u8::is_ascii_digit)
        && bytes[4] == b'-'
        && bytes[5..7].iter().all(u8::is_ascii_digit)
        && bytes[7] == b'-'
        && bytes[8..10].iter().all(u8::is_ascii_digit)
        && bytes[10] == b'T'
        && bytes[11..13].iter().all(u8::is_ascii_digit)
        && bytes[13] == b':'
        && bytes[14..16].iter().all(u8::is_ascii_digit)
        && bytes[16] == b':'
        && bytes[17..19].iter().all(u8::is_ascii_digit))
    {
        return false;
    }
    let mut index = 19;
    if bytes.get(index) == Some(&b'.') {
        index += 1;
        let start = index;
        while digit(index) {
            index += 1;
        }
        if !(1..=12).contains(&(index - start)) {
            return false;
        }
    }
    match bytes.get(index) {
        Some(b'Z') => index + 1 == bytes.len(),
        Some(b'+') | Some(b'-') => {
            index + 1 < bytes.len()
                && bytes.len() == index + 6
                && bytes[index + 1..index + 3].iter().all(u8::is_ascii_digit)
                && bytes[index + 3] == b':'
                && bytes[index + 4..index + 6].iter().all(u8::is_ascii_digit)
        }
        _ => false,
    }
}

pub fn valid_peer_sender(value: &str) -> bool {
    value.contains('@') && valid_forwarded_from(value)
}

fn valid_forwarded_from(value: &str) -> bool {
    let mut parts = value.splitn(2, '@');
    let Some(agent) = parts.next() else {
        return false;
    };
    if !valid_session(agent) {
        return false;
    }
    match parts.next() {
        None => true,
        Some(machine) => {
            !machine.is_empty()
                && machine.len() <= 80
                && machine
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
        }
    }
}

/// Local absolute path with no traversal or control characters. Both Unix
/// and Windows drive paths are accepted because the checkout is shared.
pub fn valid_file_path(value: &str) -> bool {
    if value.is_empty()
        || value.len() > 1024
        || value.contains('\0')
        || value.chars().any(char::is_control)
        || value.starts_with("//")
    {
        return false;
    }
    if value.starts_with('/') {
        let first = value[1..].split('/').next().unwrap_or("");
        if ["volumes", "network", "net"].contains(&first.to_ascii_lowercase().as_str()) {
            return false;
        }
        return !value.split('/').any(|part| part == "." || part == "..");
    }
    let bytes = value.as_bytes();
    if bytes.len() >= 3
        && bytes[0].is_ascii_alphabetic()
        && bytes[1] == b':'
        && (bytes[2] == b'\\' || bytes[2] == b'/')
    {
        return !value[3..]
            .split(|ch| ch == '\\' || ch == '/')
            .any(|part| part == "." || part == "..");
    }
    false
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StickerItem {
    pub id: String,
    pub text: String,
    pub detail: Option<String>,
    pub file: Option<String>,
    pub forwarded_from: Option<String>,
    pub forwarded_provider: Option<String>,
    pub color: Option<String>,
    pub event_id: Option<String>,
    pub event_time: Option<String>,
    pub created: Option<i64>,
}

impl StickerItem {
    pub fn forwarded(&self) -> bool {
        self.forwarded_from.is_some()
    }

    pub fn to_json(&self) -> Value {
        serde_json::json!({
            "id": self.id,
            "text": self.text,
            "detail": self.detail,
            "file": self.file,
            "forwardedFrom": self.forwarded_from,
            "forwardedProvider": self.forwarded_provider,
            "color": self.color,
            "eventID": self.event_id,
            "eventTime": self.event_time,
            "created": self.created,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShowRequest {
    pub sync: Option<Value>,
    pub reply_route: Option<String>,
    pub verified_peer: bool,
    pub request_id: String,
    pub agent: Option<String>,
    pub provider: Option<String>,
    pub title: Option<String>,
    pub reply_ready: bool,
    pub cutover: bool,
    pub items: Vec<StickerItem>,
    pub demo: Option<Value>,
    pub display_agent: Option<String>,
    pub attachments_enabled: bool,
}

fn string_field<'a>(object: &'a serde_json::Map<String, Value>, key: &str) -> Result<Option<&'a str>, String> {
    match object.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(value)) => Ok(Some(value)),
        Some(_) => Err(format!("{key} must be a string")),
    }
}

fn bool_field(object: &serde_json::Map<String, Value>, key: &str, default: bool) -> Result<bool, String> {
    match object.get(key) {
        None | Some(Value::Null) => Ok(default),
        Some(Value::Bool(value)) => Ok(*value),
        Some(_) => Err(format!("{key} must be true or false")),
    }
}

fn validate_item(value: &Value) -> Result<StickerItem, String> {
    let object = value.as_object().ok_or("sticker item must be an object")?;
    let allowed = [
        "id", "text", "detail", "file", "forwardedFrom", "forwardedProvider",
        "color", "eventID", "eventTime", "created",
    ];
    if object.keys().any(|key| !allowed.contains(&key.as_str())) {
        return Err("unknown sticker item field".to_owned());
    }
    let id = string_field(object, "id")?.ok_or("sticker item id is required")?;
    if !valid_id(id) {
        return Err("invalid sticker item id".to_owned());
    }
    let text = string_field(object, "text")?.ok_or("sticker item text is required")?;
    if !plain(text, 120) {
        return Err("invalid sticker item text".to_owned());
    }
    let detail = string_field(object, "detail")?;
    if let Some(detail) = detail {
        if !plain(detail, 240) {
            return Err("invalid sticker detail".to_owned());
        }
    }
    let file = string_field(object, "file")?;
    if let Some(file) = file {
        if !valid_file_path(file) {
            return Err("invalid sticker file path".to_owned());
        }
    }
    let forwarded_from = string_field(object, "forwardedFrom")?;
    if let Some(from) = forwarded_from {
        if !valid_forwarded_from(from) {
            return Err("invalid forwarded sender".to_owned());
        }
    }
    let forwarded_provider = string_field(object, "forwardedProvider")?;
    if let Some(provider) = forwarded_provider {
        if forwarded_from.is_none() || !valid_provider(provider) {
            return Err("invalid forwarded provider".to_owned());
        }
    }
    let color = string_field(object, "color")?;
    if let Some(color) = color {
        if !valid_color(color) {
            return Err("invalid sticker color".to_owned());
        }
    }
    let event_id = string_field(object, "eventID")?;
    let event_time = string_field(object, "eventTime")?;
    match (event_id, event_time) {
        (Some(id), Some(time)) if valid_event_id(id) && valid_event_time(time) => {}
        (None, None) => {}
        _ => return Err("eventID and eventTime must be supplied together".to_owned()),
    }
    if forwarded_from.is_some() && (file.is_some() || event_id.is_some() || event_time.is_some()) {
        return Err("forwarded stickers cannot have a file or Reader destination".to_owned());
    }
    let created = match object.get("created") {
        None | Some(Value::Null) => None,
        Some(value) => Some(value.as_i64().filter(|n| (1..=253_402_300_799).contains(n))
            .ok_or("invalid sticker creation time")?),
    };
    Ok(StickerItem {
        created,
        id: id.to_owned(),
        text: text.to_owned(),
        detail: detail.map(str::to_owned),
        file: file.map(str::to_owned),
        forwarded_from: forwarded_from.map(str::to_owned),
        forwarded_provider: forwarded_provider.map(str::to_owned),
        color: color.map(str::to_owned),
        event_id: event_id.map(str::to_owned),
        event_time: event_time.map(str::to_owned),
    })
}

/// Normalize a Demo mask update. A bare boolean comes from the cockpit's
/// reconnect sync; `true` carries no identity words, so it must fail closed
/// (hide everything) until a complete mask is supplied. An active object with
/// malformed users/hosts/words is also treated as blocked.
pub fn normalize_demo(value: &Value) -> Result<Value, String> {
    let off = || {
        serde_json::json!({
            "active": false, "blocked": false, "users": [], "hosts": [],
            "words": [], "hideLocations": false
        })
    };
    let blocked = || {
        serde_json::json!({
            "active": true, "blocked": true, "users": [], "hosts": [],
            "words": [], "hideLocations": false
        })
    };
    match value {
        Value::Bool(false) => Ok(off()),
        Value::Bool(true) => Ok(blocked()),
        Value::Object(object) => {
            let active = object
                .get("active")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            if !active {
                return Ok(off());
            }
            let string_array = |key: &str| -> Option<Vec<String>> {
                object.get(key).and_then(Value::as_array).and_then(|array| {
                    array
                        .iter()
                        .map(|entry| entry.as_str().map(str::to_owned))
                        .collect::<Option<Vec<String>>>()
                })
            };
            let (Some(users), Some(hosts)) = (string_array("users"), string_array("hosts")) else {
                return Ok(blocked());
            };
            let words = match object.get("words") {
                None | Some(Value::Null) => Vec::new(),
                Some(_) => match string_array("words") {
                    Some(words) => words,
                    None => return Ok(blocked()),
                },
            };
            let blocked_flag = object
                .get("blocked")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            let hide_locations = object
                .get("hideLocations")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            Ok(serde_json::json!({
                "active": true,
                "blocked": blocked_flag,
                "users": users,
                "hosts": hosts,
                "words": words,
                "hideLocations": hide_locations,
            }))
        }
        _ => Err("demo configuration must be an object or boolean".to_owned()),
    }
}

/// Pick the Demo mask for a new sticker. A request with its own mask is
/// authoritative (it was built by the cockpit for the current Demo state and
/// refreshes the shared value). A request without a mask inherits an active
/// Demo mask so a window created while Demo turns on cannot briefly show the
/// original text while it loads.
pub fn effective_demo_for_show(
    request_demo: Option<&Value>,
    latest_demo: Option<&Value>,
) -> Option<Value> {
    match request_demo {
        Some(demo) => Some(demo.clone()),
        None => latest_demo
            .filter(|demo| demo.get("active").and_then(Value::as_bool).unwrap_or(false))
            .cloned(),
    }
}

/// The OS window title must never expose the agent name while Demo is active,
/// including a window created during the ON transition before the page loads.
pub fn window_title_for_show(request_title: Option<&str>, demo: Option<&Value>) -> String {
    if demo
        .and_then(|demo| demo.get("active"))
        .and_then(Value::as_bool)
        .unwrap_or(false)
    {
        return "ORRERY".to_owned();
    }
    request_title
        .map(str::trim)
        .filter(|title| !title.is_empty())
        .unwrap_or("ORRERY")
        .to_owned()
}

pub fn valid_sync_key(key: &Value) -> bool {
    let token = |value: &Value, limit: usize| value.as_str().is_some_and(|s|
        !s.is_empty() && s.len() <= limit &&
        s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-'));
    key.as_object().is_some_and(|o| o.len() == 3)
        && token(&key["origin_instance"], 64)
        && token(&key["request_id"], 48)
        && key["sender_id"].as_i64().is_some_and(|n| n > 0)
}

pub fn parse_sync(raw: &str) -> Option<Value> {
    let value: Value = serde_json::from_str(raw).ok()?;
    (value.as_object()?.len() == 2 && valid_sync_key(&value["key"])
        && value["revision"].as_i64()? > 0).then_some(value)
}

pub fn validate_request(value: &Value) -> Result<ShowRequest, String> {
    let bytes = serde_json::to_vec(value).map_err(|_| "invalid sticker request")?;
    if bytes.len() > MAX_REQUEST_BYTES {
        return Err("sticker request exceeds 32 KiB".to_owned());
    }
    let object = value.as_object().ok_or("sticker request must be an object")?;
    let raw_items = object
        .get("items")
        .and_then(Value::as_array)
        .ok_or("sticker request needs items")?;
    if raw_items.is_empty() || raw_items.len() > MAX_ITEMS {
        return Err("expected 1 to 8 sticker items".to_owned());
    }
    let mut items = Vec::with_capacity(raw_items.len());
    let mut seen = HashSet::new();
    for raw in raw_items {
        let item = validate_item(raw)?;
        if !seen.insert(item.id.clone()) {
            return Err("repeated sticker item id".to_owned());
        }
        items.push(item);
    }
    let request_id = match string_field(object, "requestId")
        .or_else(|_| string_field(object, "request_id"))?
    {
        Some(id) => id.to_owned(),
        None => items[0].id.clone(),
    };
    if !valid_request_id(&request_id) {
        return Err("invalid sticker request id".to_owned());
    }
    let agent = string_field(object, "agent")?;
    if let Some(agent) = agent {
        if !valid_session(agent) {
            return Err("invalid sticker agent".to_owned());
        }
    }
    let provider = string_field(object, "provider")?;
    if let Some(provider) = provider {
        if !valid_provider(provider) {
            return Err("unknown sticker provider".to_owned());
        }
    }
    let title = string_field(object, "title")?;
    if let Some(title) = title {
        if title.len() > 120 || title.chars().any(|ch| ch.is_control() || bidi_control(ch)) {
            return Err("invalid sticker title".to_owned());
        }
    }
    let reply_ready = bool_field(object, "replyReady", true)?;
    let cutover = bool_field(object, "cutover", false)?;
    let demo = match object.get("demo").or_else(|| object.get("mask")) {
        None | Some(Value::Null) => None,
        Some(value) => Some(normalize_demo(value)?),
    };
    let display_agent = string_field(object, "displayAgent")?;
    if let Some(name) = display_agent {
        if name.chars().count() > 80
            || name.chars().any(|ch| ch.is_control() || bidi_control(ch))
        {
            return Err("invalid display agent".to_owned());
        }
    }
    let attachments_enabled = bool_field(object, "attachmentsEnabled", false)?;
    if agent.is_none() {
        let item = &items[0];
        if items.len() != 1
            || item.forwarded_from.is_none()
            || item.file.is_some()
            || item.event_id.is_some()
            || item.event_time.is_some()
        {
            return Err("peer stickers need one forwarded question without a destination".to_owned());
        }
    }
    let verified_peer = bool_field(object, "verifiedPeer", false)?;
    if verified_peer && (agent.is_some() || reply_ready || attachments_enabled || cutover
        || !items[0].forwarded_from.as_deref().is_some_and(valid_peer_sender))
    {
        return Err("invalid peer Reader request".to_owned());
    }
    // Only the stable eight-field composer route can cross a restart.
    // A connection-specific pin (route plus a signature) must never persist.
    let reply_route = string_field(object, "replyRoute")?.filter(|route| {
        agent.is_some() && reply_ready && !cutover && !items[0].forwarded()
            && serde_json::from_str::<Vec<Value>>(route).is_ok_and(|fields| {
                fields.len() == 8 && fields[0].as_str() == agent
                    && fields.iter().all(|v| v.is_string() || v.is_number() || v.is_null())
            })
    });
    let sync = match string_field(object, "sync")? {
        None => None,
        Some(raw) if items.len() == 1 && items[0].id == request_id =>
            Some(parse_sync(raw).ok_or("invalid sticker sync")?),
        Some(_) => return Err("invalid synchronized card".into()),
    };
    Ok(ShowRequest {
        sync,
        reply_route: reply_route.map(str::to_owned),
        verified_peer,
        request_id,
        agent: agent.map(str::to_owned),
        provider: provider.map(str::to_owned),
        title: title.map(str::to_owned),
        reply_ready,
        cutover,
        items,
        demo,
        display_agent: display_agent.map(str::to_owned),
        attachments_enabled,
    })
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

impl Rect {
    pub fn right(self) -> f64 {
        self.x + self.width
    }

    pub fn bottom(self) -> f64 {
        self.y + self.height
    }

    pub fn intersects(self, other: Rect) -> bool {
        self.x < other.right()
            && other.x < self.right()
            && self.y < other.bottom()
            && other.y < self.bottom()
    }

    pub fn inset(self, amount: f64) -> Rect {
        Rect {
            x: self.x + amount,
            y: self.y + amount,
            width: (self.width - amount * 2.0).max(0.0),
            height: (self.height - amount * 2.0).max(0.0),
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Monitor {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub work: Rect,
    pub scale: f64,
    pub primary: bool,
}

impl Monitor {
    pub fn center(&self) -> (f64, f64) {
        (
            self.x + self.width / 2.0,
            self.y + self.height / 2.0,
        )
    }

    pub fn contains(&self, x: f64, y: f64) -> bool {
        x >= self.x && x < self.x + self.width && y >= self.y && y < self.y + self.height
    }
}

pub fn monitor_for(monitors: &[Monitor], x: f64, y: f64) -> Option<&Monitor> {
    monitors
        .iter()
        .find(|monitor| monitor.contains(x, y))
        .or_else(|| {
            monitors.iter().min_by(|a, b| {
                let da = (a.center().0 - x).powi(2) + (a.center().1 - y).powi(2);
                let db = (b.center().0 - x).powi(2) + (b.center().1 - y).powi(2);
                da.partial_cmp(&db).unwrap_or(std::cmp::Ordering::Equal)
            })
        })
}

fn rect_matches(a: Rect, b: Rect) -> bool {
    (a.x - b.x).abs() < 1.0
        && (a.y - b.y).abs() < 1.0
        && (a.width - b.width).abs() < 1.0
        && (a.height - b.height).abs() < 1.0
}

#[derive(Debug, Clone, PartialEq)]
pub struct SavedPlacement {
    pub x: f64,
    pub y: f64,
    pub work: Rect,
    pub folded_origin: Option<(f64, f64)>,
    pub folded_moved: bool,
}

impl SavedPlacement {
    pub fn to_json(&self) -> Value {
        let mut obj = serde_json::json!({
            "x": self.x,
            "y": self.y,
            "work": {
                "x": self.work.x,
                "y": self.work.y,
                "width": self.work.width,
                "height": self.work.height,
            },
            "foldedMoved": self.folded_moved,
        });
        if let Some((fx, fy)) = self.folded_origin {
            obj["foldedOrigin"] = serde_json::json!([fx, fy]);
        }
        obj
    }

    pub fn from_json(value: &Value) -> Option<Self> {
        let num = |v: &Value| v.as_f64().filter(|n| n.is_finite());
        let x = num(value.get("x")?)?;
        let y = num(value.get("y")?)?;
        let work_obj = value.get("work")?;
        let work = Rect {
            x: num(work_obj.get("x")?)?,
            y: num(work_obj.get("y")?)?,
            width: num(work_obj.get("width")?)?,
            height: num(work_obj.get("height")?)?,
        };
        if work.width <= 0.0 || work.height <= 0.0 {
            return None;
        }
        let folded_origin = value.get("foldedOrigin").and_then(|v| {
            let arr = v.as_array()?;
            if arr.len() != 2 {
                return None;
            }
            Some((num(&arr[0])?, num(&arr[1])?))
        });
        let folded_moved = value
            .get("foldedMoved")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        Some(Self {
            x,
            y,
            work,
            folded_origin,
            folded_moved,
        })
    }
}

pub fn clamp_drag_rect(base: Rect, monitors: &[Monitor]) -> Rect {
    let center_x = base.x + base.width / 2.0;
    let center_y = base.y + base.height / 2.0;
    let Some(target) = monitor_for(monitors, center_x, center_y) else {
        return base;
    };
    let mut min_x = target.work.x;
    let mut min_y = target.work.y;
    let mut max_x = target.work.right();
    let mut max_y = target.work.bottom();
    for monitor in monitors {
        let full = Rect {
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
        };
        if full.intersects(base) {
            min_x = min_x.min(monitor.work.x);
            min_y = min_y.min(monitor.work.y);
            max_x = max_x.max(monitor.work.right());
            max_y = max_y.max(monitor.work.bottom());
        }
    }
    let max_left = (max_x - base.width).max(min_x);
    let max_top = (max_y - base.height).max(min_y);
    Rect {
        x: base.x.clamp(min_x, max_left),
        y: base.y.clamp(min_y, max_top),
        ..base
    }
}

pub fn clamp_to_work(rect: Rect, monitors: &[Monitor]) -> Rect {
    let center_x = rect.x + rect.width / 2.0;
    let center_y = rect.y + rect.height / 2.0;
    let Some(monitor) = monitor_for(monitors, center_x, center_y) else {
        return rect;
    };
    let work = monitor.work;
    let width = rect.width.min(work.width).max(0.0);
    let height = rect.height.min(work.height).max(0.0);
    let max_x = (work.x + work.width - width).max(work.x);
    let max_y = (work.y + work.height - height).max(work.y);
    Rect {
        x: rect.x.clamp(work.x, max_x),
        y: rect.y.clamp(work.y, max_y),
        width,
        height,
    }
}

/// Place a new stack at the top-right of a work area, avoiding existing
/// stacks. Negative monitor coordinates and high-DPI scaling are already in
/// logical coordinates by the caller.
pub fn place_stack(
    monitors: &[Monitor],
    width: f64,
    height: f64,
    existing: &[Rect],
) -> Result<Rect, String> {
    if !width.is_finite() || width <= 0.0 || !height.is_finite() || height <= 0.0 {
        return Err("invalid sticker size".to_owned());
    }
    let candidates: Vec<&Monitor> = monitors
        .iter()
        .filter(|monitor| monitor.work.width >= width)
        .collect();
    if candidates.is_empty() {
        return Err("no display is wide enough for stickers".to_owned());
    }
    let mut ordered = candidates.clone();
    if let Some(index) = ordered.iter().position(|monitor| monitor.primary) {
        ordered.swap(0, index);
    }
    for monitor in &ordered {
        let work = monitor.work;
        let space_height = height.min(work.height).max(HEADER_HEIGHT.min(work.height));
        let margin = 10.0_f64.min((work.width - width).max(0.0));
        let top = work.y + 12.0_f64.min((work.height - space_height).max(0.0));
        let stride = width + 10.0;
        let mut column = 0_u32;
        loop {
            let x = work.x + work.width - width - margin - f64::from(column) * stride;
            if x < work.x - 0.5 {
                break;
            }
            let mut y = top;
            while y + space_height <= work.bottom() + 0.5 {
                let candidate = Rect { x, y, width, height: space_height };
                if !existing
                    .iter()
                    .any(|used| candidate.inset(-6.0).intersects(*used))
                {
                    return Ok(candidate);
                }
                y += 18.0;
            }
            column += 1;
            if column > 16 {
                break;
            }
        }
    }
    // No non-overlapping slot was found (the screen may already be full of
    // stickers that stay until dismissed). Never reject a new question: use a
    // cascade offset inside the primary/first work area so the newest window
    // is still visible and can be dragged.
    for monitor in &ordered {
        let work = monitor.work;
        let space_height = height.min(work.height).max(HEADER_HEIGHT.min(work.height));
        let margin = 10.0_f64.min((work.width - width).max(0.0));
        let max_x = (work.x + work.width - width).max(work.x);
        let max_y = (work.bottom() - space_height).max(work.y);
        let base_x = (work.x + work.width - width - margin).clamp(work.x, max_x);
        let base_y = (work.y + 12.0).clamp(work.y, max_y);
        let step = 24.0_f64;
        for index in 0..512_u32 {
            let offset = f64::from(index) * step;
            let x = (base_x - offset).clamp(work.x, max_x);
            let y = (base_y + offset).clamp(work.y, max_y);
            let candidate = Rect {
                x,
                y,
                width,
                height: space_height,
            };
            if !existing
                .iter()
                .any(|used| (used.x - x).abs() < 1.0 && (used.y - y).abs() < 1.0)
            {
                return Ok(candidate);
            }
        }
        return Ok(Rect {
            x: base_x,
            y: base_y,
            width,
            height: space_height,
        });
    }
    Err("no room for another sticker stack on this display".to_owned())
}

/// Keep a window inside the current work area after a display or scale
/// change. Windows are never closed by a layout change, so choose the
/// nearest remaining display and clamp position and size into its work area.
pub fn refit_bounds(bounds: Rect, monitors: &[Monitor]) -> Rect {
    let center_x = bounds.x + bounds.width / 2.0;
    let center_y = bounds.y + bounds.height / 2.0;
    let Some(monitor) = monitor_for(monitors, center_x, center_y) else {
        return bounds;
    };
    let work = monitor.work;
    let width = bounds.width.min(work.width).max(1.0);
    let height = bounds.height.min(work.height).max(1.0);
    let max_x = (work.x + work.width - width).max(work.x);
    let max_y = (work.y + work.height - height).max(work.y);
    Rect {
        x: bounds.x.clamp(work.x, max_x),
        y: bounds.y.clamp(work.y, max_y),
        width,
        height,
    }
}

fn rect_contains(outer: Rect, inner: Rect) -> bool {
    outer.x <= inner.x + 0.5
        && outer.y <= inner.y + 0.5
        && outer.right() >= inner.right() - 0.5
        && outer.bottom() >= inner.bottom() - 0.5
}

/// Refit after a display change without ending up completely hidden behind
/// another sticker. If clamping puts two windows at the same spot, cascade
/// the later one by 24 logical px until it is no longer fully covered.
fn refit_avoiding_overlap(bounds: Rect, monitors: &[Monitor], placed: &[Rect]) -> Rect {
    let base = refit_bounds(bounds, monitors);
    let covered = |candidate: Rect, placed: &[Rect]| {
        placed.iter().any(|other| {
            rect_contains(*other, candidate)
                || ((other.x - candidate.x).abs() < 1.0 && (other.y - candidate.y).abs() < 1.0)
        })
    };
    if !covered(base, placed) {
        return base;
    }
    let Some(monitor) = monitor_for(
        monitors,
        base.x + base.width / 2.0,
        base.y + base.height / 2.0,
    ) else {
        return base;
    };
    let work = monitor.work;
    let max_x = (work.x + work.width - base.width).max(work.x);
    let max_y = (work.y + work.height - base.height).max(work.y);
    let start_x = if base.x + 24.0 <= max_x {
        base.x + 24.0
    } else {
        work.x
    };
    let start_y = if base.y + 24.0 <= max_y {
        base.y + 24.0
    } else {
        work.y
    };
    let mut candidate = Rect {
        x: start_x,
        y: start_y,
        ..base
    };
    for _ in 0..256 {
        if !covered(candidate, placed) {
            return candidate;
        }
        if candidate.x + 24.0 <= max_x {
            candidate.x += 24.0;
        } else {
            candidate.x = work.x;
            if candidate.y + 24.0 <= max_y {
                candidate.y += 24.0;
            } else {
                candidate.y = work.y;
            }
        }
    }
    candidate
}

pub fn work_area_of(monitors: &[Monitor], bounds: Rect) -> Option<Rect> {
    monitor_for(
        monitors,
        bounds.x + bounds.width / 2.0,
        bounds.y + bounds.height / 2.0,
    )
    .map(|monitor| monitor.work)
}

#[derive(Debug, Clone, PartialEq)]
pub struct RegionRect {
    pub id: Option<String>,
    pub kind: Option<String>,
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
    pub radius: f64,
}


pub fn parse_region_rects(
    value: Option<&Value>,
    width: f64,
    height: f64,
    scale: f64,
) -> Result<Vec<RegionRect>, String> {
    let scale = if scale.is_finite() && scale > 0.0 { scale } else { 1.0 };
    let Some(value) = value else {
        return Ok(vec![RegionRect {
            id: None,
            kind: None,
            x: 0.0,
            y: 0.0,
            width,
            height,
            radius: 15.0 * scale,
        }]);
    };
    let Some(array) = value.as_array() else {
        return Err("rects must be an array".to_owned());
    };
    if array.is_empty() {
        return Ok(vec![RegionRect {
            id: None,
            kind: None,
            x: 0.0,
            y: 0.0,
            width,
            height,
            radius: 15.0 * scale,
        }]);
    }
    if array.len() > 32 {
        return Err("too many region rectangles".to_owned());
    }
    let mut result = Vec::with_capacity(array.len());
    for raw in array {
        let object = raw.as_object().ok_or("region rectangle must be an object")?;
        let number = |key: &str| -> Result<f64, String> {
            object
                .get(key)
                .and_then(Value::as_f64)
                .filter(|value| value.is_finite())
                .ok_or_else(|| format!("region rectangle {key} must be a number"))
        };
        let x = number("x")? * scale;
        let y = number("y")? * scale;
        let w = number("w")? * scale;
        let h = number("h")? * scale;
        let radius = object.get("radius").and_then(Value::as_f64).unwrap_or(0.0) * scale;
        if !radius.is_finite() || radius < 0.0 {
            return Err("region radius must be non-negative".to_owned());
        }
        let tolerance = 2.0 * scale;
        if w <= 0.0 || h <= 0.0 || w > width + tolerance || h > height + tolerance {
            return Err("region rectangle size out of bounds".to_owned());
        }
        if x < -scale || y < -scale || x + w > width + tolerance || y + h > tolerance + height {
            return Err("region rectangle outside window".to_owned());
        }
        let id = match object.get("id") {
            None | Some(Value::Null) => None,
            Some(Value::String(id)) if valid_id(id) => Some(id.clone()),
            Some(_) => return Err("invalid region rectangle id".to_owned()),
        };
        let kind = match object.get("kind") {
            None | Some(Value::Null) => None,
            Some(Value::String(kind)) if matches!(kind.as_str(), "header" | "card") => Some(kind.clone()),
            Some(_) => return Err("invalid region rectangle kind".to_owned()),
        };
        result.push(RegionRect {
            id,
            kind,
            x: x.max(0.0),
            y: y.max(0.0),
            width: w.min(width),
            height: h.min(height),
            radius: radius.min(w.min(h) / 2.0),
        });
    }
    Ok(result)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Destination {
    Peer(String),
    Local { session: String, event_id: Option<String>, event_time: Option<String> },
}

impl Destination {
    pub fn to_json(&self) -> Value {
        let (session, event_id, event_time) = match self {
            Self::Peer(sender) => return serde_json::json!({"peerSender": sender}),
            Self::Local { session, event_id, event_time } => (session, event_id, event_time),
        };
        let mut object = serde_json::Map::new();
        object.insert("session".to_owned(), Value::String(session.clone()));
        if let (Some(id), Some(time)) = (event_id, event_time) {
            object.insert("eventID".to_owned(), Value::String(id.clone()));
            object.insert("eventTime".to_owned(), Value::String(time.clone()));
        }
        Value::Object(object)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PickedFile {
    pub path: String,
    pub source_version: String,
}

impl PickedFile {
    pub fn name(&self) -> String {
        let trimmed = self.path.trim_end_matches(['/', '\\']);
        trimmed
            .rsplit(['/', '\\'])
            .next()
            .unwrap_or(trimmed)
            .to_owned()
    }

    pub fn to_json(&self) -> Value {
        serde_json::json!({
            "path": self.path,
            "sourceVersion": self.source_version,
            "name": self.name(),
        })
    }
}

struct CardRoute {
    serial: u64,
    original_id: String,
    request: std::sync::Arc<ShowRequest>,
}

pub struct StickerSession {
    routes: HashMap<String, CardRoute>,
    pub label: String,
    pub url: String,
    pub stack_width: f64,
    pub css_scale: f64,
    pub unfolded_origin: Option<(f64, f64)>,
    /// Where the person left the folded header. It is kept as it was put, also while a display is away.
    pub folded_origin: Option<(f64, f64)>,
    /// The folded header was dragged, so the stack opens there and not where it was folded.
    pub folded_moved: bool,
    /// Last user-chosen unfolded origin and display work area, preserved while a display is unplugged.
    pub home_origin: Option<(f64, f64)>,
    pub home_work: Option<Rect>,
    /// Skip default top-right re-placement on the initial resize when restored from saved placement.
    pub placed_from_saved: bool,
    pub items: Vec<StickerItem>,
    pub files: HashMap<String, Vec<PickedFile>>,
    pub sending: HashSet<String>,
    pub demo: Option<Value>,
    pub shown: bool,
    pub bounds: Rect,
    pub rects: Vec<RegionRect>,
    pub drag_expanded: bool,
    pub drag_origin: Option<Rect>,
    pub drag_work: Option<Rect>,
    pub drag_start_scale: Option<f64>,
}

impl StickerSession {
    pub fn sync_for(&self, id: &str) -> Option<&Value> {
        self.routes.get(id)?.request.sync.as_ref()
    }

    fn prepend(&mut self, mut request: ShowRequest, serial: u64) {
        self.demo = request.demo.take();
        let mut items = std::mem::take(&mut request.items);
        let request = std::sync::Arc::new(request);
        let first = self.routes.is_empty();
        for (index, item) in items.iter_mut().enumerate() {
            let original_id = item.id.clone();
            if !first {
                // ':' cannot occur in a validated wire item ID.
                item.id = format!("r{serial}:{index}");
            }
            self.routes.insert(item.id.clone(), CardRoute {
                serial,
                original_id,
                request: request.clone(),
            });
        }
        self.items.splice(0..0, items);
    }

    pub fn local_id(&self, request: &str, original: &str) -> Option<String> {
        self.routes.iter().find_map(|(key, route)| {
            (route.request.request_id == request && route.original_id == original).then(|| key.clone())
        })
    }

    pub fn ids_for(&self, request: &str) -> Vec<String> {
        self.items.iter().filter_map(|item| {
            let route = &self.routes[&item.id];
            (route.request.request_id == request).then(|| route.original_id.clone())
        }).collect()
    }

    pub fn window_title(&self) -> String {
        // Keep the original title independent of visual order. Forwarded
        // questions can have different senders behind the same relay.
        let Some(first) = self.routes.values().min_by_key(|route| route.serial) else {
            return "ORRERY".to_owned();
        };
        let mut senders = self.items.iter().map(|item| {
            item.forwarded_from.as_deref().or(self.routes[&item.id].request.agent.as_deref())
        });
        if let Some(sender) = senders.next() {
            if senders.any(|other| other != sender) {
                return "ORRERY".to_owned();
            }
        }
        window_title_for_show(first.request.title.as_deref(), self.demo.as_ref())
    }

    pub fn newest_request(&self) -> &str {
        &self.routes[&self.items[0].id].request.request_id
    }

    pub fn item(&self, id: &str) -> Option<&StickerItem> {
        self.items.iter().find(|item| item.id == id)
    }

    pub fn destination(&self, id: &str) -> Option<Destination> {
        let request = &self.routes.get(id)?.request;
        let item = self.item(id)?;
        if request.verified_peer {
            return Some(Destination::Peer(item.forwarded_from.clone()?));
        }
        // Forwarded items cannot carry events. A local relay keeps its own Reader.
        Some(Destination::Local {
            session: request.agent.clone()?,
            event_id: item.event_id.clone(),
            event_time: item.event_time.clone(),
        })
    }

    pub fn can_reply(&self, id: &str) -> Result<(), String> {
        let request = &self.routes.get(id).ok_or("invalid")?.request;
        if request.cutover {
            return Err("cutover".to_owned());
        }
        if !request.reply_ready {
            return Err("unavailable".to_owned());
        }
        let item = self.item(id).ok_or_else(|| "invalid".to_owned())?;
        if item.forwarded() && !request.verified_peer {
            return Err("invalid".to_owned());
        }
        if self.sending.contains(id) {
            return Err("busy".to_owned());
        }
        Ok(())
    }

    pub fn render_state(&self) -> Value {
        self.render_batch(None)
    }

    pub fn render_batch(&self, only: Option<&str>) -> Value {
        let items: Vec<Value> = self
            .items
            .iter()
            .filter(|item| only.map_or(true, |id| self.routes[&item.id].request.request_id == id))
            .map(|item| {
                let request = &self.routes[&item.id].request;
                let files: Vec<Value> = self
                    .files
                    .get(&item.id)
                    .map(|files| files.iter().map(PickedFile::to_json).collect())
                    .unwrap_or_default();
                let mut value = item.to_json();
                if let Some(sync) = &request.sync {
                    value["sync"] = sync.clone();
                }
                value["agent"] = serde_json::json!(request.agent.as_deref().unwrap_or("Peer Mail"));
                value["displayAgent"] = serde_json::json!(request.display_agent);
                value["provider"] = serde_json::json!(request.provider);
                value["readerAvailable"] = Value::Bool(request.agent.is_some() || request.verified_peer);
                value["verifiedPeer"] = Value::Bool(request.verified_peer);
                value["attachmentsEnabled"] = Value::Bool(request.attachments_enabled);
                if let Some(object) = value.as_object_mut() {
                    object.insert(
                        "replyReady".to_owned(),
                        Value::Bool(request.reply_ready && !request.cutover && (!item.forwarded() || request.verified_peer)),
                    );
                    object.insert("needsCutover".to_owned(), Value::Bool(request.cutover && !item.forwarded()));
                    object.insert("sending".to_owned(), Value::Bool(self.sending.contains(&item.id)));
                    object.insert("draft".to_owned(), Value::String(String::new()));
                    object.insert("files".to_owned(), Value::Array(files));
                    object.insert("sendState".to_owned(), Value::String("idle".to_owned()));
                    object.insert("sendStatus".to_owned(), Value::String(String::new()));
                }
                value
            })
            .collect();
        serde_json::json!({
            "requestId": only.unwrap_or_else(|| self.newest_request()),
            "oneList": true,
            "folded": false,
            "selected": null,
            "bounds": {"width": self.stack_width, "workWidth": null, "workHeight": null, "padding": 8},
            "demo": self.demo.clone().unwrap_or_else(|| serde_json::json!({
                "active": false, "blocked": false, "users": [], "hosts": [], "words": [], "hideLocations": false
            })),
            "items": items,
        })
    }
}

pub enum BeginShow {
    Appended { label: String },
    Created { label: String, bounds: Rect },
    Duplicate { label: String },
}

#[derive(Debug, Clone, PartialEq)]
pub enum ResizeOutcome {
    Applied { bounds: Rect, rects: Vec<RegionRect>, initial: bool },
    UnknownWindow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CloseOutcome {
    RequestClosed { request_id: String },
    Removed { remaining: usize },
    Finished { request_id: String, reason: String },
    UnknownWindow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReplyAttempt {
    pub original_id: String,
    pub request_id: String,
    pub agent: Option<String>,
    pub reply_route: Option<String>,
    pub question: String,
    pub text: String,
    pub files: Vec<PickedFile>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReplyFinish {
    pub request_id: String,
    pub status: String,
    pub clear_files: bool,
}

pub struct StickerStore {
    next_id: u64,
    sessions: HashMap<String, StickerSession>,
    requests: HashMap<String, String>,
    preferred_placement: Option<SavedPlacement>,
}

impl Default for StickerStore {
    fn default() -> Self {
        Self::new()
    }
}

impl StickerStore {
    pub fn new() -> Self {
        Self {
            next_id: 0,
            sessions: HashMap::new(),
            requests: HashMap::new(),
            preferred_placement: None,
        }
    }

    pub fn preferred_placement(&self) -> Option<&SavedPlacement> {
        self.preferred_placement.as_ref()
    }

    pub fn set_preferred_placement(&mut self, placement: SavedPlacement) {
        self.preferred_placement = Some(placement);
    }

    pub fn session(&self, label: &str) -> Option<&StickerSession> {
        self.sessions.get(label)
    }

    pub fn label_for_request(&self, request_id: &str) -> Option<String> {
        let label = self.requests.get(request_id)?;
        self.sessions.contains_key(label).then(|| label.clone())
    }

    pub fn sessions(&self) -> impl Iterator<Item = &StickerSession> {
        self.sessions.values()
    }

    // Snapshot local IDs, not the sender's request IDs, before releasing the
    // store lock to contact the webview. Legacy cards have no trusted key.
    pub fn synced_cards(&self) -> Vec<(String, String, Value)> {
        let mut cards = Vec::new();
        for session in self.sessions() {
            for item in &session.items {
                if let Some(sync) = session.sync_for(&item.id) {
                    cards.push((session.label.clone(), item.id.clone(), sync.clone()));
                }
            }
        }
        cards
    }

    pub fn begin_show(
        &mut self,
        request: ShowRequest,
        url: String,
        monitors: &[Monitor],
    ) -> Result<BeginShow, String> {
        if let Some(label) = self.requests.get(&request.request_id) {
            if self.sessions.contains_key(label) {
                return Ok(BeginShow::Duplicate { label: label.clone() });
            }
        }
        self.next_id = self.next_id.wrapping_add(1);
        let saved = self
            .preferred_placement
            .clone()
            .filter(|placement| monitors.iter().any(|m| rect_matches(m.work, placement.work)));
        let target = saved
            .as_ref()
            .and_then(|placement| monitors.iter().find(|m| rect_matches(m.work, placement.work)))
            .or_else(|| monitors.iter().find(|m| m.primary))
            .or_else(|| monitors.first());
        if let Some(session) = self.sessions.values_mut().find(|session| {
            target.is_some() && work_area_of(monitors, session.bounds) == target.map(|m| m.work)
        }) {
            if session.url != url {
                return Err("sticker origin changed".to_owned());
            }
            let label = session.label.clone();
            self.requests.insert(request.request_id.clone(), label.clone());
            session.prepend(request, self.next_id);
            return Ok(BeginShow::Appended { label });
        }
        let width = MAX_WIDTH.min(
            target
                .map(|monitor| monitor.work.width)
                .unwrap_or(MAX_WIDTH),
        );
        if width < MIN_WIDTH {
            return Err("display too narrow for stickers".to_owned());
        }
        let existing: Vec<Rect> = self.sessions.values().map(|session| session.bounds).collect();
        let screens = target.map(std::slice::from_ref).unwrap_or(monitors);
        let (bounds, home_origin, home_work, placed_from_saved, folded_origin) =
            if let Some(ref placement) = saved {
                let clamped = clamp_to_work(
                    Rect {
                        x: placement.x,
                        y: placement.y,
                        width,
                        height: INITIAL_STACK_HEIGHT,
                    },
                    screens,
                );
                (
                    clamped,
                    Some((clamped.x, clamped.y)),
                    Some(placement.work),
                    true,
                    placement.folded_origin,
                )
            } else {
                (
                    place_stack(screens, width, INITIAL_STACK_HEIGHT, &existing)?,
                    None,
                    None,
                    false,
                    None,
                )
            };
        let label = format!("sticker-{:x}", self.next_id);
        let mut session = StickerSession {
            routes: HashMap::new(),
            label: label.clone(),
            url,
            stack_width: bounds.width,
            css_scale: 1.0,
            unfolded_origin: home_origin,
            folded_origin,
            folded_moved: false,
            home_origin,
            home_work,
            placed_from_saved,
            items: Vec::new(),
            files: HashMap::new(),
            sending: HashSet::new(),
            demo: None,
            shown: false,
            bounds,
            rects: vec![RegionRect {
                id: None,
                kind: None,
                x: 0.0,
                y: 0.0,
                width: bounds.width,
                height: bounds.height,
                radius: 15.0,
            }],
            drag_expanded: false,
            drag_origin: None,
            drag_work: None,
            drag_start_scale: None,
        };
        self.requests.insert(request.request_id.clone(), label.clone());
        session.prepend(request, self.next_id);
        self.sessions.insert(label.clone(), session);
        Ok(BeginShow::Created { label, bounds })
    }

    /// Keep the page order across a reload. Ignore stale drag events if
    /// another request arrived or a card disappeared during the drag.
    pub fn reorder(&mut self, label: &str, ids: &[String]) -> bool {
        let Some(session) = self.sessions.get_mut(label) else { return false };
        if ids.len() != session.items.len() {
            return false;
        }
        let mut ranks = HashMap::new();
        for (index, id) in ids.iter().enumerate() {
            if !session.routes.contains_key(id) || ranks.insert(id.as_str(), index).is_some() {
                return false;
            }
        }
        session.items.sort_unstable_by_key(|item| ranks[item.id.as_str()]);
        true
    }

    pub fn set_css_scale(&mut self, label: &str, scale: f64) {
        if let Some(session) = self.sessions.get_mut(label) {
            if scale.is_finite() && (0.25..=8.0).contains(&scale) {
                session.css_scale = scale;
            }
        }
    }

    pub fn css_scale(&self, label: &str) -> f64 {
        self.sessions
            .get(label)
            .map(|session| session.css_scale)
            .unwrap_or(1.0)
    }

    pub fn resize(
        &mut self,
        label: &str,
        payload: &Value,
        monitors: &[Monitor],
    ) -> ResizeOutcome {
        if !self.sessions.contains_key(label) {
            return ResizeOutcome::UnknownWindow;
        }
        let occupied_folded: Vec<Rect> = self
            .sessions
            .values()
            .filter(|session| session.label != label && session.stack_width <= 100.0)
            .map(|session| session.bounds)
            .collect();
        let existing: Vec<Rect> = self
            .sessions
            .values()
            .filter(|session| session.label != label)
            .map(|session| session.bounds)
            .collect();
        let Some(session) = self.sessions.get_mut(label) else {
            return ResizeOutcome::UnknownWindow;
        };
        let Some(object) = payload.as_object() else {
            return ResizeOutcome::UnknownWindow;
        };
        let number = |key: &str| {
            object
                .get(key)
                .and_then(Value::as_f64)
                .filter(|n| n.is_finite())
        };
        let Some(raw_width) = number("width") else {
            return ResizeOutcome::UnknownWindow;
        };
        let Some(raw_height) = number("height") else {
            return ResizeOutcome::UnknownWindow;
        };
        // JS reports CSS px. Monitors and window geometry here are OS logical
        // px, so text scaling (dpr / monitor scale) is applied when crossing
        // the boundary.
        let k = session.css_scale;
        let width_css = raw_width.clamp(1.0, MAX_WIDTH);
        let width = width_css * k;
        let height_css = raw_height.clamp(1.0, MAX_HEIGHT);
        let mut height = height_css * k;
        let initial = object.get("initial").and_then(Value::as_bool).unwrap_or(false);
        let explicit_origin = matches!(
            (number("globalX"), number("globalY")),
            (Some(_), Some(_))
        );
        let was_folded = session.stack_width <= 100.0;
        let folded = width_css <= 100.0;
        let unfolded_from_moved = was_folded && !folded && session.folded_moved;
        let saved_origin = session.unfolded_origin;
        let mut base = if let (Some(x), Some(y)) = (number("globalX"), number("globalY")) {
            Rect {
                x: x * k,
                y: y * k,
                width,
                height,
            }
        } else {
            let dx = number("deltaX").unwrap_or(0.0) * k;
            let dy = number("deltaY").unwrap_or(0.0) * k;
            let (mut x, mut y) = (session.bounds.x + dx, session.bounds.y + dy);
            if was_folded && !folded && !explicit_origin {
                let tab = session.bounds;
                if session.folded_moved {
                    // Open away from the closer side of the screen.
                    let center = tab.x + tab.width / 2.0;
                    let left = monitor_for(monitors, center, tab.y + tab.height / 2.0)
                        .map_or(true, |m| center < m.work.x + m.work.width / 2.0);
                    x = if left { tab.x } else { tab.right() - width };
                    y = tab.y;
                } else if let Some((saved_x, saved_y)) = saved_origin {
                    x = saved_x;
                    y = saved_y;
                }
            }
            Rect {
                x,
                y,
                width,
                height,
            }
        };
        // Growth must not move a long inbox to a vertically adjacent screen.
        let home = monitor_for(monitors,
            session.bounds.x + session.bounds.width / 2.0,
            session.bounds.y + session.bounds.height / 2.0);
        if initial && !explicit_origin {
            if session.placed_from_saved {
                session.placed_from_saved = false;
            } else {
                // The provisional placement was computed before the WebView told
                // us its devicePixelRatio. Re-run the slot placement with the real
                // logical size so the window stays at the top-right and stacked
                // windows keep avoiding each other.
                let reserved = raw_height.max(INITIAL_STACK_HEIGHT) * k;
                let screens = home.map(std::slice::from_ref).unwrap_or(monitors);
                if let Ok(placed) = place_stack(screens, width, reserved, &existing) {
                    base.x = placed.x;
                    base.y = placed.y;
                }
            }
        }
        let screens = if explicit_origin { monitors } else {
            home.map(std::slice::from_ref).unwrap_or(monitors)
        };
        let mut bounds = clamp_to_work(base, screens);
        // Keep the window inside its monitor when the content grows.
        if let Some(work) = monitor_for(
            monitors,
            bounds.x + bounds.width / 2.0,
            bounds.y + bounds.height / 2.0,
        )
        .map(|m| m.work)
        {
            height = height.min(work.height);
            bounds.height = height;
            bounds = clamp_to_work(bounds, monitors);
        }
        if let (true, Some((x, y))) = (folded, session.folded_origin) {
            bounds = clamp_to_work(Rect { x, y, ..bounds }, monitors);
        } else if folded {
            // Match the Mac stack: a folded header parks on the closer side of
            // the work area in 46 CSS px rows, avoiding other folded headers,
            // and unfolding returns to the previous origin.
            if let Some(work) = monitor_for(
                monitors,
                bounds.x + bounds.width / 2.0,
                bounds.y + bounds.height / 2.0,
            )
            .map(|m| m.work)
            {
                let middle = work.x + work.width / 2.0;
                let prefer_left = bounds.x + bounds.width / 2.0 < middle;
                let row_step = 46.0 * k;
                let rows = ((work.height / row_step).floor() as i32).max(1);
                let preferred = (((work.bottom() - bounds.bottom()) / row_step).floor() as i32)
                    .clamp(0, rows - 1);
                let mut placed = None;
                for side_index in 0..2 {
                    let left = if side_index == 0 {
                        prefer_left
                    } else {
                        !prefer_left
                    };
                    for offset in 0..rows {
                        let row = (preferred + offset) % rows;
                        let candidate = Rect {
                            x: if left {
                                work.x
                            } else {
                                work.x + work.width - bounds.width
                            },
                            y: work.bottom() - bounds.height - f64::from(row) * row_step,
                            width: bounds.width,
                            height: bounds.height,
                        };
                        if !occupied_folded
                            .iter()
                            .any(|used| candidate.inset(-k).intersects(*used))
                        {
                            placed = Some(candidate);
                            break;
                        }
                    }
                    if placed.is_some() {
                        break;
                    }
                }
                if let Some(slot) = placed {
                    bounds = slot;
                } else {
                    bounds.x = if prefer_left {
                        work.x
                    } else {
                        work.x + work.width - bounds.width
                    };
                }
                bounds = clamp_to_work(bounds, monitors);
            }
        } else {
            session.unfolded_origin = Some((bounds.x, bounds.y));
            session.folded_moved = false;
        }
        let rects = parse_region_rects(
            object.get("rects"),
            bounds.width,
            bounds.height,
            k,
        )
        .unwrap_or_else(|_| {
            vec![RegionRect {
                id: None,
                kind: None,
                x: 0.0,
                y: 0.0,
                width: bounds.width,
                height: bounds.height,
                radius: 15.0 * k,
            }]
        });
        session.bounds = bounds;
        session.rects = rects;
        session.stack_width = width_css;
        session.drag_expanded = false;
        if initial {
            session.shown = true;
        }
        let updated_placement = if unfolded_from_moved {
            session.home_origin = Some((bounds.x, bounds.y));
            work_area_of(monitors, bounds).map(|work| {
                session.home_work = Some(work);
                SavedPlacement {
                    x: bounds.x,
                    y: bounds.y,
                    work,
                    folded_origin: session.folded_origin,
                    folded_moved: false,
                }
            })
        } else {
            None
        };
        let out_bounds = session.bounds;
        let out_rects = session.rects.clone();
        if let Some(placement) = updated_placement {
            self.preferred_placement = Some(placement);
        }
        ResizeOutcome::Applied {
            bounds: out_bounds,
            rects: out_rects,
            initial,
        }
    }

    pub fn take_drag_scale_change(&mut self, label: &str, monitors: &[Monitor]) -> bool {
        let Some(session) = self.sessions.get_mut(label) else {
            return false;
        };
        let Some(start_scale) = session.drag_start_scale.take() else {
            return false;
        };
        let after_scale = monitor_for(
            monitors,
            session.bounds.x + session.bounds.width / 2.0,
            session.bounds.y + session.bounds.height / 2.0,
        )
        .map(|monitor| monitor.scale);
        after_scale.is_some_and(|scale| (scale - start_scale).abs() > 0.01)
    }

    pub fn move_window(
        &mut self,
        label: &str,
        dx: f64,
        dy: f64,
        monitors: &[Monitor],
    ) -> Option<Rect> {
        self.move_window_drag(label, dx, dy, true, monitors)
    }

    pub fn move_window_drag(
        &mut self,
        label: &str,
        dx: f64,
        dy: f64,
        ended: bool,
        monitors: &[Monitor],
    ) -> Option<Rect> {
        let (bounds, saved) = {
            let session = self.sessions.get_mut(label)?;
            let k = session.css_scale;
            let base = Rect {
                x: session.bounds.x + dx * k,
                y: session.bounds.y + dy * k,
                ..session.bounds
            };
            let from_scale = monitor_for(
                monitors,
                session.bounds.x + session.bounds.width / 2.0,
                session.bounds.y + session.bounds.height / 2.0,
            )
            .map(|monitor| monitor.scale);
            if session.drag_start_scale.is_none() {
                session.drag_start_scale = from_scale;
            }
            let target = if ended {
                clamp_to_work(base, monitors)
            } else {
                clamp_drag_rect(base, monitors)
            };
            let from = std::mem::replace(&mut session.bounds, target);
            let moved = (session.bounds.x - from.x, session.bounds.y - from.y);
            if session.stack_width > 100.0 {
                session.unfolded_origin = Some((session.bounds.x, session.bounds.y));
                session.folded_origin =
                    session.folded_origin.map(|(x, y)| (x + moved.0, y + moved.1));
            } else if moved != (0.0, 0.0) || (ended && session.folded_moved) {
                session.folded_origin = Some((session.bounds.x, session.bounds.y));
                session.folded_moved = true;
            }
            let saved = if ended {
                session.placed_from_saved = false;
                if session.stack_width > 100.0 {
                    session.home_origin = Some((session.bounds.x, session.bounds.y));
                }
                work_area_of(monitors, session.bounds).map(|work| {
                    session.home_work = Some(work);
                    SavedPlacement {
                        x: session.bounds.x,
                        y: session.bounds.y,
                        work,
                        folded_origin: session.folded_origin,
                        folded_moved: session.folded_moved,
                    }
                })
            } else {
                None
            };
            (session.bounds, saved)
        };
        if let Some(placement) = saved {
            self.preferred_placement = Some(placement);
        }
        Some(bounds)
    }

    pub fn set_demo(&mut self, label: &str, demo: Value) {
        if let Some(session) = self.sessions.get_mut(label) {
            session.demo = Some(demo);
        }
    }

    pub fn enable_peer_reply(&mut self, request: &str) -> Option<(String, String)> {
        let label = self.label_for_request(request)?;
        let session = self.sessions.get_mut(&label)?;
        let id = session.local_id(request, request)?;
        let route = session.routes.get_mut(&id)?;
        if !route.request.verified_peer {
            return None;
        }
        std::sync::Arc::make_mut(&mut route.request).reply_ready = true;
        Some((label, id))
    }

    pub fn mark_shown(&mut self, label: &str) {
        if let Some(session) = self.sessions.get_mut(label) {
            session.shown = true;
        }
    }

    /// Re-fit every visible sticker window after the display layout changed.
    /// Returns the windows to re-apply even when the logical rectangle did
    /// not move (a scale change still needs new physical dimensions).
    pub fn refit_all(&mut self, monitors: &[Monitor]) -> Vec<(String, Rect, Vec<RegionRect>)> {
        let labels: Vec<String> = self
            .sessions
            .iter()
            .filter(|(_, session)| session.shown)
            .map(|(label, _)| label.clone())
            .collect();
        let mut placed: Vec<Rect> = Vec::new();
        let mut updates = Vec::new();
        for label in labels {
            let Some(session) = self.sessions.get_mut(&label) else {
                continue;
            };
            let from = match session.folded_origin {
                Some((x, y)) if session.stack_width <= 100.0 => Rect { x, y, ..session.bounds },
                _ => match session.home_origin {
                    Some((x, y)) if session.stack_width > 100.0 => Rect { x, y, ..session.bounds },
                    _ => session.bounds,
                },
            };
            let refitted = refit_avoiding_overlap(from, monitors, &placed);
            session.bounds = refitted;
            if session.stack_width > 100.0 {
                session.unfolded_origin = Some((refitted.x, refitted.y));
            }
            placed.push(refitted);
            updates.push((label, refitted, session.rects.clone()));
        }
        updates
    }

    pub fn begin_drag(&mut self, label: &str, monitors: &[Monitor]) -> Option<(Rect, Rect)> {
        let session = self.sessions.get_mut(label)?;
        let origin = session.bounds;
        let work = work_area_of(monitors, origin)?;
        session.drag_expanded = true;
        session.drag_origin = Some(origin);
        session.drag_work = Some(work);
        Some((work, origin))
    }

    pub fn end_drag(&mut self, label: &str) {
        if let Some(session) = self.sessions.get_mut(label) {
            session.drag_expanded = false;
            session.drag_origin = None;
            session.drag_work = None;
        }
    }

    /// Dismiss one card or (when `id` is None) the whole stack. A card that
    /// is being sent can still be dismissed; the pending delivery is refused
    /// by the app layer, never counted as approval.
    pub fn close(&mut self, label: &str, id: Option<&str>) -> CloseOutcome {
        let Some(session) = self.sessions.get_mut(label) else {
            return CloseOutcome::UnknownWindow;
        };
        let Some(id) = id else {
            let request_id = session.newest_request().to_owned();
            self.finish(label);
            return CloseOutcome::Finished { request_id, reason: "dismissed".to_owned() };
        };
        let Some(route) = session.routes.remove(id) else {
            return CloseOutcome::UnknownWindow;
        };
        let request_id = route.request.request_id.clone();
        session.items.retain(|item| item.id != id);
        session.files.remove(id);
        session.sending.remove(id);
        if session.routes.values().any(|r| r.request.request_id == request_id) {
            return CloseOutcome::Removed { remaining: session.items.len() };
        }
        self.requests.remove(&request_id);
        if session.items.is_empty() {
            self.sessions.remove(label);
            CloseOutcome::Finished { request_id, reason: "dismissed".to_owned() }
        } else {
            CloseOutcome::RequestClosed { request_id }
        }
    }

    pub fn finish(&mut self, label: &str) -> Vec<String> {
        self.sessions.remove(label);
        let mut removed = Vec::new();
        self.requests.retain(|id, owner| {
            if owner == label {
                removed.push(id.clone());
                return false;
            }
            true
        });
        removed
    }

    pub fn begin_reply(&mut self, label: &str, id: &str, text: &str) -> Result<ReplyAttempt, String> {
        let session = self.sessions.get_mut(label).ok_or("unavailable")?;
        session.can_reply(id)?;
        if text.len() > MAX_REPLY_BYTES || text.contains('\0') {
            return Err("invalid".to_owned());
        }
        if text.chars().any(|ch| {
            let code = ch as u32;
            code < 0x20 && ch != '\n' && ch != '\t' || code == 0x7f
        }) {
            return Err("invalid".to_owned());
        }
        let files = session.files.get(id).cloned().unwrap_or_default();
        if text.trim().is_empty() && files.is_empty() {
            return Err("invalid".to_owned());
        }
        let question = session.item(id).ok_or("invalid")?.text.clone();
        let route = &session.routes[id];
        session.sending.insert(id.to_owned());
        Ok(ReplyAttempt {
            original_id: route.original_id.clone(),
            request_id: route.request.request_id.clone(),
            agent: route.request.agent.clone(),
            reply_route: route.request.reply_route.clone(),
            question,
            text: text.to_owned(),
            files,
        })
    }

    pub fn finish_reply(&mut self, label: &str, id: &str, status: &str) -> Option<ReplyFinish> {
        let session = self.sessions.get_mut(label)?;
        session.sending.remove(id);
        let clear_files = status == "accepted";
        if clear_files {
            session.files.remove(id);
        }
        Some(ReplyFinish {
            request_id: session.routes.get(id)?.request.request_id.clone(),
            status: status.to_owned(),
            clear_files,
        })
    }

    #[allow(dead_code)]
    pub fn add_files(&mut self, label: &str, id: &str, picked: Vec<PickedFile>) -> Result<Vec<PickedFile>, String> {
        let session = self.sessions.get_mut(label).ok_or("unavailable")?;
        if !session.item(id).is_some_and(|item| !item.forwarded()) {
            return Err("invalid".to_owned());
        }
        let list = session.files.entry(id.to_owned()).or_default();
        for file in picked {
            if list.len() >= MAX_FILES {
                return Err("files".to_owned());
            }
            if !valid_file_path(&file.path) {
                return Err("invalid".to_owned());
            }
            if !list.iter().any(|existing| existing.path == file.path) {
                list.push(file);
            }
        }
        Ok(list.clone())
    }

    pub fn remove_file(&mut self, label: &str, id: &str, index: usize) -> Option<Vec<PickedFile>> {
        let session = self.sessions.get_mut(label)?;
        let list = session.files.get_mut(id)?;
        if index >= list.len() {
            return None;
        }
        list.remove(index);
        Some(list.clone())
    }

    #[allow(dead_code)]
    pub fn files(&self, label: &str, id: &str) -> Vec<PickedFile> {
        self.sessions
            .get(label)
            .and_then(|session| session.files.get(id))
            .cloned()
            .unwrap_or_default()
    }

    pub fn destination(&self, label: &str, id: &str) -> Option<Destination> {
        self.sessions.get(label)?.destination(id)
    }

    pub fn item_file(&self, label: &str, id: &str) -> Option<String> {
        self.sessions
            .get(label)?
            .item(id)?
            .file
            .clone()
    }

    /// The file of a card, or which ledger row a card from another computer shows. The cockpit opens it.
    pub fn attachment(&self, label: &str, id: &str) -> Option<Value> {
        if let Some(file) = self.item_file(label, id) {
            let request = &self.sessions.get(label)?.routes.get(id)?.request;
            let sender = request.sync.as_ref().map(|s| s["key"]["sender_id"].to_string());
            return Some(serde_json::json!({"file":file,"session":request.agent,"senderId":sender}));
        }
        let session = self.sessions.get(label)?;
        let sync = session.routes.get(id)?.request.sync.as_ref()?;
        let peer = session.item(id)?.forwarded_from.as_ref()?;
        Some(serde_json::json!({"attachment": sync.to_string(), "peerSender": peer}))
    }
}

/// Keyboard rule mirrored by `stickers.js`: Enter inserts a newline, and only
/// Ctrl+Enter (Windows/Linux) or Command+Enter (macOS) submits, never while an
/// IME composition is active (including the legacy keyCode 229 signal).
#[allow(dead_code)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EnterAction {
    Newline,
    Send,
    None,
}

#[allow(dead_code)]
pub fn enter_action(
    key_is_enter: bool,
    ctrl: bool,
    meta: bool,
    alt: bool,
    shift: bool,
    composing: bool,
    key_code_229: bool,
    macos: bool,
) -> EnterAction {
    if !key_is_enter {
        return EnterAction::None;
    }
    if composing || key_code_229 {
        return EnterAction::Newline;
    }
    let submit = if macos {
        meta && !ctrl && !alt && !shift
    } else {
        ctrl && !meta && !alt && !shift
    };
    if submit {
        EnterAction::Send
    } else {
        EnterAction::Newline
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn monitors() -> Vec<Monitor> {
        vec![
            Monitor {
                x: 0.0, y: 0.0, width: 1920.0, height: 1080.0,
                work: Rect { x: 0.0, y: 0.0, width: 1920.0, height: 1040.0 },
                scale: 1.0, primary: true,
            },
            Monitor {
                x: -1600.0, y: 0.0, width: 1600.0, height: 900.0,
                work: Rect { x: -1600.0, y: 0.0, width: 1600.0, height: 860.0 },
                scale: 1.5, primary: false,
            },
        ]
    }

    fn request(id: &str, text: &str) -> Value {
        json!({
            "requestId": id,
            "agent": "SampleAgent",
            "provider": "anthropic",
            "seconds": 300,
            "items": [{
                "id": "q1",
                "text": text,
                "detail": "Details",
                "file": "/example/report",
                "color": "mint",
                "eventID": "42",
                "eventTime": "2026-01-02T12:00:00Z"
            }]
        })
    }

    #[test]
    fn creation_time_survives_pending_json_without_changing_reader_time() {
        let mut item = request("q1", "Proceed?")["items"][0].clone();
        assert_eq!(validate_item(&item).unwrap().created, None);
        item["created"] = json!(1797809100);
        let card = validate_item(&item).unwrap();
        assert_eq!(card.created, Some(1797809100));
        assert_eq!(validate_item(&card.to_json()).unwrap(), card);
        item["created"] = json!(true);
        assert!(validate_item(&item).is_err());
    }

    #[test]
    fn sync_requires_the_complete_key_and_int64_revision() {
        let sync = json!({"key":{"origin_instance":"example","request_id":"one","sender_id":i64::MAX},
                          "revision":i64::MAX});
        let mut card = request("q1", "Proceed?");
        card["sync"] = json!(sync.to_string());
        assert_eq!(validate_request(&card).unwrap().sync, Some(sync.clone()));
        for field in ["origin_instance", "request_id", "sender_id"] {
            let mut invalid = sync.clone();
            invalid["key"][field] = Value::Null;
            assert!(parse_sync(&invalid.to_string()).is_none());
        }
        for revision in [json!(0), json!(true), json!(u64::MAX)] {
            let mut invalid = sync.clone();
            invalid["revision"] = revision;
            assert!(parse_sync(&invalid.to_string()).is_none());
        }
    }

    #[test]
    fn validates_sticker_requests_like_the_mac_helper() {
        let good = validate_request(&request("req-1", "Proceed?")).unwrap();
        assert_eq!(good.items.len(), 1);
        assert_eq!(good.agent.as_deref(), Some("SampleAgent"));

        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["text"] = json!("two\nlines");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["id"] = json!("../escape");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["file"] = json!("/example/../secret");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["file"] = json!("file:///example");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["forwardedFrom"] = json!("Peer@lab");
        assert!(validate_request(&bad).is_err(), "forwarded stickers cannot keep a file");
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["text"] = json!("x".repeat(121));
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["eventTime"] = json!("2026-01-02T12:00:00");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["items"][0]["color"] = json!("red");
        assert!(validate_request(&bad).is_err());
        let mut bad = request("req-1", "Proceed?");
        bad["provider"] = json!("../other");
        assert!(validate_request(&bad).is_err());
        for provider in ["meta", "mistral"] {
            let mut maker = request("req-1", "Proceed?");
            maker["provider"] = json!(provider);
            assert_eq!(validate_request(&maker).unwrap().provider.as_deref(), Some(provider));
        }
        let mut peer = json!({
            "requestId": "peer-1", "seconds": 300,
            "items": [{"id": "peer", "text": "Review?", "forwardedFrom": "Peer@lab"}]
        });
        assert!(validate_request(&peer).is_ok());
        peer["items"] = json!([{"id": "peer", "text": "Review?", "forwardedFrom": "Peer@lab", "file": "/example/a"}]);
        assert!(validate_request(&peer).is_err());
    }

    #[test]
    fn show_is_deduplicated_and_has_a_tight_top_right_window() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, bounds } = store
            .begin_show(req.clone(), "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert_eq!(bounds.width, 402.0);
        assert_eq!(bounds.height, INITIAL_STACK_HEIGHT);
        assert!(bounds.right() <= 1920.0 && bounds.y >= 0.0);
        let BeginShow::Duplicate { label: duplicate } = store
            .begin_show(req.clone(), "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected duplicate") };
        assert_eq!(duplicate, label);
        assert_eq!(store.sessions().count(), 1);
    }

    #[test]
    fn window_title_tracks_senders_and_demo() {
        let mut store = StickerStore::new();
        let screens = monitors();
        let show = |store: &mut StickerStore, id: &str, agent: &str| {
            let mut value = request(id, "Proceed?");
            value["agent"] = json!(agent);
            value["title"] = json!(if id == "req-b" { "New title" } else { agent });
            store.begin_show(validate_request(&value).unwrap(), String::new(), &screens).unwrap();
        };
        show(&mut store, "req-a", "SampleAlpha");
        let label = store.label_for_request("req-a").unwrap();
        let title = |store: &StickerStore| store.session(&label).unwrap().window_title();
        show(&mut store, "req-b", "SampleAlpha");
        assert_eq!(title(&store), "SampleAlpha");
        store.set_demo(&label, json!({"active":true}));
        assert_eq!(title(&store), "ORRERY");
        store.set_demo(&label, json!({"active":false}));
        show(&mut store, "req-c", "SampleBeta");
        assert_eq!(title(&store), "ORRERY");
        let key = store.session(&label).unwrap().local_id("req-c", "q1").unwrap();
        store.close(&label, Some(&key));
        assert_eq!(title(&store), "SampleAlpha");
    }

    #[test]
    fn shared_window_routes_equal_item_ids_independently() {
        let mut store = StickerStore::new();
        let show = |store: &mut StickerStore, value: Value| {
            store.begin_show(validate_request(&value).unwrap(), String::new(), &monitors()).unwrap();
        };
        show(&mut store, request("req-a", "First?"));
        let label = store.label_for_request("req-a").unwrap();
        let mut second = request("req-b", "Next?");
        second["agent"] = json!("SampleBeta");
        show(&mut store, second);
        assert_eq!(store.sessions().count(), 1);
        let key = store.session(&label).unwrap().items[0].id.clone();
        assert_ne!(key, "q1");
        assert!(!store.reorder(&label, &[key.clone(), key.clone()]));
        assert!(store.reorder(&label, &["q1".to_owned(), key.clone()]));
        assert_eq!(store.session(&label).unwrap().items[0].id, "q1");
        store.add_files(&label, "q1", vec![PickedFile {
            path: "/example/report".to_owned(),
            source_version: "1:2:3:4:5".to_owned(),
        }]).unwrap();
        assert!(store.files(&label, &key).is_empty());
        assert_eq!(store.destination(&label, &key).unwrap().to_json()["session"], "SampleBeta");
        let attempt = store.begin_reply(&label, &key, "Yes").unwrap();
        assert_eq!(attempt.request_id, "req-b");
        assert_eq!(attempt.original_id, "q1");
        assert_eq!(store.session(&label).unwrap().local_id("req-b", "q1"), Some(key.clone()));
        assert!(store.session(&label).unwrap().local_id("req-b", "q2").is_none());
        assert_eq!(store.close(&label, Some("q1")), CloseOutcome::RequestClosed {
            request_id: "req-a".to_owned(),
        });
        assert!(store.label_for_request("req-a").is_none());
        assert_eq!(store.finish_reply(&label, &key, "refused").unwrap().request_id, "req-b");
        assert!(store.begin_reply(&label, &key, "Retry").is_ok());
    }

    #[test]
    fn synced_close_targets_only_the_remapped_card_in_a_mixed_stack() {
        let mut store = StickerStore::new();
        let legacy = validate_request(&request("legacy", "Same question")).unwrap();
        let BeginShow::Created { label, .. } = store.begin_show(legacy, "fixture".into(), &monitors()).unwrap()
            else { panic!("expected a new stack") };
        let key = json!({"origin_instance":"desk","sender_id":i64::MAX,"request_id":"remote"});
        let mut card = request("q1", "Same question");
        card["sync"] = json!(json!({"key":key,"revision":1}).to_string());
        store.begin_show(validate_request(&card).unwrap(), "fixture".into(), &monitors()).unwrap();
        let cards = store.synced_cards();
        assert_eq!(cards.len(), 1);
        let (window, id, sync) = &cards[0];
        assert_eq!(window, &label);
        assert_eq!(id, "r2:0");
        assert_eq!(sync["key"], key);
        assert_eq!(store.attachment(window, id), Some(json!({"file":"/example/report",
            "session":"SampleAgent","senderId":i64::MAX.to_string()})), "a card of this computer");
        assert_eq!(store.close(window, Some(id)), CloseOutcome::RequestClosed { request_id:"q1".into() });
        assert!(store.synced_cards().is_empty());
        assert_eq!(store.session(window).unwrap().items[0].id, "q1");
    }

    #[test]
    fn close_removes_one_card_and_finishes_the_last() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let mut value = request("req-1", "Proceed?");
        value["items"] = json!([
            {"id": "q1", "text": "One"},
            {"id": "q2", "text": "Two"}
        ]);
        let req = validate_request(&value).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert_eq!(store.close(&label, Some("q1")), CloseOutcome::Removed { remaining: 1 });
        assert_eq!(store.session(&label).unwrap().items.len(), 1);
        assert_eq!(
            store.close(&label, Some("q2")),
            CloseOutcome::Finished { request_id: "req-1".to_owned(), reason: "dismissed".to_owned() }
        );
        assert!(store.session(&label).is_none());
    }

    #[test]
    fn reply_is_single_flight_and_keeps_files_until_accepted() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        store
            .add_files(&label, "q1", vec![PickedFile {
                path: "/example/report".to_owned(),
                source_version: "1:2:3:4:5".to_owned(),
            }])
            .unwrap();
        let attempt = store.begin_reply(&label, "q1", "One").unwrap();
        assert_eq!(attempt.files.len(), 1);
        assert_eq!(store.begin_reply(&label, "q1", "Two"), Err("busy".to_owned()));
        let finish = store.finish_reply(&label, "q1", "refused").unwrap();
        assert!(!finish.clear_files);
        assert_eq!(store.files(&label, "q1").len(), 1);
        assert!(store.begin_reply(&label, "q1", "Two").is_ok());
        let finish = store.finish_reply(&label, "q1", "accepted").unwrap();
        assert!(finish.clear_files);
        assert!(store.files(&label, "q1").is_empty());
        assert!(store.begin_reply(&label, "q1", "   ").is_err());
    }

    #[test]
    fn only_verified_peers_can_reply_without_a_local_destination() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let mut value = request("req-1", "Proceed?");
        value["items"] = json!([{
            "id": "q1", "text": "Review?", "forwardedFrom": "Peer@lab"
        }]);
        let req = validate_request(&value).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert_eq!(store.begin_reply(&label, "q1", "Hello"), Err("invalid".to_owned()));
        assert_eq!(store.destination(&label, "q1").unwrap().to_json()["session"], "SampleAgent");
        let peer = validate_request(&json!({
            "requestId": "peer-1", "seconds": 300,
            "items": [{"id": "peer", "text": "Review?", "forwardedFrom": "Peer@lab"}]
        }))
        .unwrap();
        let url = store.session(&label).unwrap().url.clone();
        store.begin_show(peer, url, &monitors).unwrap();
        let key = store.session(&label).unwrap().local_id("peer-1", "peer").unwrap();
        assert!(store.destination(&label, &key).is_none());
        assert!(store.begin_reply(&label, &key, "Hello").is_err());
        value["verifiedPeer"] = json!(true);
        assert!(validate_request(&value).is_err());
        let verified = validate_request(&json!({
            "requestId": "peer-2", "verifiedPeer": true, "replyReady": false,
            "sync": json!({"key":{"origin_instance":"desk","request_id":"one","sender_id":7},"revision":3}).to_string(),
            "items": [{"id": "peer-2", "text": "Review?", "forwardedFrom": "Peer@lab"}]
        })).unwrap();
        let url = store.session(&label).unwrap().url.clone();
        store.begin_show(verified, url, &monitors).unwrap();
        let key = store.session(&label).unwrap().local_id("peer-2", "peer-2").unwrap();
        assert_eq!(store.destination(&label, &key).unwrap().to_json(), json!({"peerSender":"Peer@lab"}));
        let file = store.attachment(&label, &key).unwrap();
        assert_eq!(file["peerSender"], "Peer@lab");
        assert!(file["attachment"].as_str().unwrap().contains("\"revision\":3"));
        assert!(store.attachment(&label, "missing").is_none());
        assert!(store.begin_reply(&label, &key, "Hello").is_err());
        assert!(store.enable_peer_reply("peer-1").is_none());
        assert_eq!(store.enable_peer_reply("peer-2"), Some((label.clone(), key.clone())));
        assert!(store.add_files(&label, &key, vec![]).is_err());
        let attempt = store.begin_reply(&label, &key, "Hello").unwrap();
        assert!(attempt.agent.is_none() && attempt.files.is_empty());
    }

    #[test]
    fn requests_without_seconds_are_accepted_and_never_expire() {
        let mut value = request("req-1", "Proceed?");
        value.as_object_mut().unwrap().remove("seconds");
        let req = validate_request(&value).unwrap();
        let mut store = StickerStore::new();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors())
            .unwrap()
        else { panic!("expected created") };
        // There is no timer or expiry state in the model: the stack stays
        // until an explicit close/reply/card removal.
        assert!(store.session(&label).is_some());
        assert_eq!(store.close(&label, None), CloseOutcome::Finished {
            request_id: "req-1".to_owned(),
            reason: "dismissed".to_owned(),
        });
    }

    #[test]
    fn display_change_refits_windows_without_full_overlap() {
        let mut store = StickerStore::new();
        let both = monitors();
        let mut labels = Vec::new();
        for (request_id, item_id) in [("req-a", "qa"), ("req-b", "qb")] {
            let mut value = request(request_id, "Proceed?");
            value["items"][0]["id"] = json!(item_id);
            let req = validate_request(&value).unwrap();
            let BeginShow::Created { label, .. } = store
                .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &both)
                .unwrap()
            else { panic!("expected created") };
            let ResizeOutcome::Applied { .. } = store.resize(
                &label,
                &json!({"initial": true, "width": 402, "height": 200,
                    "globalX": -1100.0, "globalY": 100.0, "rects": []}),
                &both,
            ) else { panic!("expected applied") };
            store.mark_shown(&label);
            labels.push(label);
        }
        // The left monitor disappears; both windows survive on the remaining
        // work area and are not completely hidden behind each other.
        let primary_only = vec![both[0].clone()];
        let updates = store.refit_all(&primary_only);
        assert_eq!(updates.len(), 2);
        let a = store.session(&labels[0]).unwrap().bounds;
        let b = store.session(&labels[1]).unwrap().bounds;
        for (session, bounds) in [(labels[0].as_str(), a), (labels[1].as_str(), b)] {
            let session = store.session(session).unwrap();
            assert!(session.bounds.x >= 0.0);
            assert!(session.bounds.right() <= primary_only[0].work.right());
            assert!(session.bounds.y >= primary_only[0].work.y);
            assert!(session.bounds.bottom() <= primary_only[0].work.bottom());
            assert_eq!(bounds, session.bounds);
        }
        assert!(!rect_contains(a, b) && !rect_contains(b, a));
        assert!((a.x - b.x).abs() > 1.0 || (a.y - b.y).abs() > 1.0);
    }

    #[test]
    fn each_display_keeps_its_own_inbox_as_cards_grow() {
        let mut screens = monitors();
        screens[1].x = 0.0;
        screens[1].work.x = 0.0;
        screens[1].y = 1080.0;
        screens[1].work.y = 1080.0;
        let mut store = StickerStore::new();
        for (id, target) in [("req-a", 0), ("req-b", 1), ("req-c", 0)] {
            for (i, screen) in screens.iter_mut().enumerate() {
                screen.primary = i == target;
            }
            let req = validate_request(&request(id, "Proceed?")).unwrap();
            store.begin_show(req, String::new(), &screens).unwrap();
        }
        assert_eq!(store.sessions().count(), 2);
        let label = store.label_for_request("req-a").unwrap();
        assert_eq!(store.label_for_request("req-c").unwrap(), label);
        store.resize(&label, &json!({"width":402, "height":4000}), &screens);
        assert!(store.session(&label).unwrap().bounds.bottom() <= screens[0].work.bottom());
    }

    #[test]
    fn a_full_screen_of_stickers_never_rejects_a_new_question() {
        let mut store = StickerStore::new();
        let monitors = vec![monitors()[0].clone()];
        for index in 0..24 {
            let req = validate_request(&request(&format!("req-{index}"), "Proceed?")).unwrap();
            store.begin_show(req, String::new(), &monitors).unwrap();
        }
        assert_eq!(store.sessions().count(), 1);
        assert_eq!(store.sessions().next().unwrap().items.len(), 24);
    }

    #[test]
    fn oversized_content_is_clamped_instead_of_rejected() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let ResizeOutcome::Applied { bounds, .. } = store.resize(
            &label,
            &json!({"initial": true, "width": 402, "height": 9999,
                "globalX": 100.0, "globalY": 50.0, "rects": []}),
            &monitors,
        ) else { panic!("expected applied") };
        assert!(bounds.height <= monitors[0].work.height);
        assert!(bounds.y >= monitors[0].work.y);
    }

    #[test]
    fn demo_updates_fail_closed_for_bare_true_and_malformed_masks() {
        let hidden = normalize_demo(&json!(true)).unwrap();
        assert_eq!(hidden["active"], true);
        assert_eq!(hidden["blocked"], true);
        let off = normalize_demo(&json!(false)).unwrap();
        assert_eq!(off["active"], false);
        let malformed = normalize_demo(&json!({"active": true})).unwrap();
        assert_eq!(malformed["blocked"], true);
        let good = normalize_demo(&json!({
            "active": true, "blocked": false, "users": ["sampleuser"],
            "hosts": ["examplehost"], "words": ["secret"], "hideLocations": true
        }))
        .unwrap();
        assert_eq!(good["blocked"], false);
        assert_eq!(good["words"][0], "secret");
        assert!(normalize_demo(&json!(7)).is_err());
    }

    #[test]
    fn rendered_state_carries_masked_metadata_without_losing_the_reader_agent() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let mut value = request("req-1", "Proceed?");
        value["displayAgent"] = json!("****** Agent");
        value["title"] = json!("ORRERY");
        value["mask"] = json!({"active": true, "blocked": false, "users": ["ExampleUser"],
            "hosts": ["lab"], "words": ["Secret"], "hideLocations": true});
        value["attachmentsEnabled"] = json!(false);
        value["items"][0]["text"] = json!("Can Secret be shown?");
        let req = validate_request(&value).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let session = store.session(&label).unwrap();
        let state = session.render_state();
        assert_eq!(state["items"][0]["agent"], "SampleAgent");
        assert_eq!(state["items"][0]["displayAgent"], "****** Agent");
        assert_eq!(state["items"][0]["attachmentsEnabled"], false);
        assert_eq!(state["demo"]["hideLocations"], true);
        assert_eq!(state["items"][0]["text"], "Can Secret be shown?");
        assert_eq!(session.destination("q1").unwrap().to_json()["session"], "SampleAgent");
        assert_eq!(state["bounds"]["width"], 402.0);
    }

    #[test]
    fn text_scaling_keeps_css_size_and_os_logical_position_separate() {
        let mut store = StickerStore::new();
        let monitors = monitors(); // primary OS scale 1.0 is fine; emulate scale 2.0
        let mut scaled = monitors.clone();
        for monitor in &mut scaled {
            monitor.scale = 2.0;
            monitor.x /= 2.0;
            monitor.y /= 2.0;
            monitor.width /= 2.0;
            monitor.height /= 2.0;
            monitor.work = Rect {
                x: monitor.work.x / 2.0,
                y: monitor.work.y / 2.0,
                width: monitor.work.width / 2.0,
                height: monitor.work.height / 2.0,
            };
        }
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &scaled)
            .unwrap()
        else { panic!("expected created") };
        // Windows text size 120% on a 200% monitor: dpr 2.4, OS scale 2.0.
        store.set_css_scale(&label, 2.4 / 2.0);
        let ResizeOutcome::Applied { bounds, rects, .. } = store.resize(
            &label,
            &json!({
                "initial": true, "width": 402, "height": 141,
                "rects": [
                    {"id": "header", "kind": "header", "x": 0, "y": 0, "w": 402, "h": 42, "radius": 15},
                    {"id": "q1", "kind": "card", "x": 0, "y": 45, "w": 402, "h": 96, "radius": 15}
                ]
            }),
            &scaled,
        ) else { panic!("expected applied") };
        assert!((bounds.width - 402.0 * 1.2).abs() < 0.01);
        assert!((bounds.height - 141.0 * 1.2).abs() < 0.01);
        assert_eq!(store.session(&label).unwrap().stack_width, 402.0);
        assert!((rects[1].height - 96.0 * 1.2).abs() < 0.01);
        // A folded 92 CSS px header is 110.4 OS logical px, still detected as folded.
        let ResizeOutcome::Applied { bounds: folded, .. } = store.resize(
            &label,
            &json!({"width": 92, "height": 42,
                "rects": [{"id": "header", "kind": "header", "x": 0, "y": 0, "w": 92, "h": 42, "radius": 15}]}),
            &scaled,
        ) else { panic!("expected applied") };
        assert!((folded.width - 92.0 * 1.2).abs() < 0.01);
        assert_eq!(folded.right(), scaled[0].work.right());
    }

    #[test]
    fn folding_parks_the_header_at_the_edge_and_restores_the_origin() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, bounds } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let ResizeOutcome::Applied { bounds: open, .. } = store.resize(
            &label,
            &json!({"width": 402, "height": 200, "globalX": 1500.0, "globalY": 40.0, "rects": []}),
            &monitors,
        ) else { panic!("expected applied") };
        let ResizeOutcome::Applied { bounds: folded, .. } = store.resize(
            &label,
            &json!({"width": 92, "height": 42, "deltaX": -200.0, "deltaY": 0.0,
                "rects": [{"id": "header", "kind": "header", "x": 0, "y": 0, "w": 92, "h": 42, "radius": 15}]}),
            &monitors,
        ) else { panic!("expected applied") };
        assert_eq!(folded.width, 92.0);
        assert_eq!(folded.right(), 1920.0, "folded header should park on the right edge");
        let ResizeOutcome::Applied { bounds: restored, .. } = store.resize(
            &label,
            &json!({"width": 402, "height": 200, "deltaX": 0.0, "deltaY": 0.0, "rects": []}),
            &monitors,
        ) else { panic!("expected applied") };
        assert_eq!(restored.x, open.x);
        assert_eq!(restored.y, open.y);
        assert_eq!(bounds.width, 402.0);
    }

    #[test]
    fn a_dragged_folded_header_stays_and_opens_where_it_was_left() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let work = monitors[0].work;
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let size = |store: &mut StickerStore, width: f64, height: f64, screens: &[Monitor]| {
            let ResizeOutcome::Applied { bounds, .. } = store.resize(
                &label, &json!({"width": width, "height": height, "rects": []}), screens,
            ) else { panic!("expected applied") };
            bounds
        };
        // Put the folded header at a place, from wherever it is.
        let put = |store: &mut StickerStore, x: f64, y: f64| {
            let from = store.session(&label).unwrap().bounds;
            store.move_window(&label, x - from.x, y - from.y, &monitors).unwrap()
        };
        store.mark_shown(&label);
        size(&mut store, 402.0, 200.0, &monitors);
        size(&mut store, 92.0, 42.0, &monitors);
        let left = put(&mut store, 300.0, 200.0);
        assert_eq!((left.x, left.y), (300.0, 200.0), "it does not snap to a side");
        assert_eq!(size(&mut store, 92.0, 42.0, &monitors).x, 300.0, "a new sticker leaves it there");
        // On the left half it opens to the right, on the right half to the left.
        let open = size(&mut store, 402.0, 200.0, &monitors);
        assert_eq!((open.x, open.y), (300.0, 200.0));
        assert_eq!(size(&mut store, 92.0, 42.0, &monitors).x, 300.0);
        let right = put(&mut store, 1500.0, 200.0);
        let open = size(&mut store, 402.0, 200.0, &monitors);
        assert_eq!((open.right(), open.y), (right.right(), 200.0));
        // Folded again, it is where it was left. Unmoved, it opens where the stack was.
        assert_eq!(size(&mut store, 92.0, 42.0, &monitors).x, 1500.0);
        assert_eq!(size(&mut store, 402.0, 200.0, &monitors).x, open.x);
        // Moving the open stack takes that place along.
        store.move_window(&label, -100.0, 50.0, &monitors).unwrap();
        let folded = size(&mut store, 92.0, 42.0, &monitors);
        assert_eq!((folded.x, folded.y), (1400.0, 250.0));
        // In a corner the stack stays on the screen, and the place is still the corner.
        put(&mut store, 9000.0, 9000.0);
        let corner = store.session(&label).unwrap().bounds;
        assert_eq!((corner.right(), corner.bottom()), (work.right(), work.bottom()));
        let open = size(&mut store, 402.0, 500.0, &monitors);
        assert_eq!((open.right(), open.bottom()), (work.right(), work.bottom()));
        assert_eq!(size(&mut store, 92.0, 42.0, &monitors), corner);
        // On a smaller display it is in view, and it returns with the display.
        let mut small = monitors[0].clone();
        small.width = 1280.0;
        small.height = 720.0;
        small.work = Rect { x: 0.0, y: 0.0, width: 1280.0, height: 680.0 };
        let shown = store.refit_all(&[small.clone()])[0].1;
        assert!(shown.right() <= 1280.0 && shown.bottom() <= 680.0);
        assert_eq!(store.refit_all(&monitors)[0].1, corner);
    }

    #[test]
    fn stack_drag_moves_across_monitors_persists_and_survives_unplug() {
        let primary = Monitor {
            x: 0.0, y: 0.0, width: 1920.0, height: 1080.0,
            work: Rect { x: 0.0, y: 0.0, width: 1920.0, height: 1040.0 },
            scale: 1.0, primary: true,
        };
        // Secondary on the left, shorter, different vertical offset and DPI scale.
        let left = Monitor {
            x: -1440.0, y: 120.0, width: 1440.0, height: 900.0,
            work: Rect { x: -1440.0, y: 120.0, width: 1440.0, height: 860.0 },
            scale: 2.0, primary: false,
        };
        // Secondary above primary.
        let above = Monitor {
            x: 0.0, y: -1080.0, width: 1920.0, height: 1080.0,
            work: Rect { x: 0.0, y: -1080.0, width: 1920.0, height: 1040.0 },
            scale: 1.5, primary: false,
        };
        let side_by_side = vec![primary.clone(), left.clone()];

        // Straddling the seam mid-drag must not jump horizontally or vertically.
        let straddle = Rect { x: -200.0, y: 200.0, width: 402.0, height: 220.0 };
        let dragged = clamp_drag_rect(straddle, &side_by_side);
        assert_eq!(dragged, straddle);

        // Straddling vertical seam between primary and above must not jump.
        let stacked = vec![primary.clone(), above.clone()];
        let v_straddle = Rect { x: 300.0, y: -80.0, width: 402.0, height: 220.0 };
        assert_eq!(clamp_drag_rect(v_straddle, &stacked), v_straddle);

        // Outer edge still clamps.
        let off_left = clamp_drag_rect(
            Rect { x: -2000.0, y: 200.0, width: 402.0, height: 220.0 },
            &side_by_side,
        );
        assert_eq!(off_left.x, left.work.x);

        // Move open stack from primary to left monitor.
        let mut store = StickerStore::new();
        let req1 = validate_request(&request("req-m1", "First?")).unwrap();
        let BeginShow::Created { label, bounds } = store
            .begin_show(req1, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &side_by_side)
            .unwrap()
        else { panic!("expected created") };
        store.mark_shown(&label);
        let mid = store
            .move_window_drag(&label, -200.0 - bounds.x, 300.0 - bounds.y, false, &side_by_side)
            .unwrap();
        assert_eq!(mid.x, -200.0, "no seam jump during drag");
        let settled = store
            .move_window_drag(&label, -400.0, 0.0, true, &side_by_side)
            .unwrap();
        assert_eq!(settled.x, -600.0);
        assert!(store.take_drag_scale_change(&label, &side_by_side));
        let saved = store.preferred_placement().cloned().expect("placement saved");
        assert_eq!(SavedPlacement::from_json(&saved.to_json()), Some(saved.clone()));

        // Next sticker appends to the moved stack on the left monitor.
        let req2 = validate_request(&request("req-m2", "Second?")).unwrap();
        let outcome = store
            .begin_show(req2, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &side_by_side)
            .unwrap();
        assert!(matches!(outcome, BeginShow::Appended { label: ref l } if l == &label));

        // Unplug left monitor -> moves to primary; reconnect -> returns to saved spot on left.
        let only_primary = vec![primary.clone()];
        let fallback = store.refit_all(&only_primary)[0].1;
        assert!(fallback.x >= primary.work.x && fallback.right() <= primary.work.right());
        let restored = store.refit_all(&side_by_side)[0].1;
        assert_eq!((restored.x, restored.y), (settled.x, settled.y));

        // Restart with saved placement opens on the left monitor at the saved spot.
        let mut restarted = StickerStore::new();
        restarted.set_preferred_placement(saved);
        let req3 = validate_request(&request("req-m3", "After restart?")).unwrap();
        let BeginShow::Created { label: rlabel, bounds: rbounds } = restarted
            .begin_show(req3, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &side_by_side)
            .unwrap()
        else { panic!("expected created on restart") };
        assert_eq!((rbounds.x, rbounds.y), (settled.x, settled.y));
        let ResizeOutcome::Applied { bounds: init_bounds, .. } = restarted.resize(
            &rlabel,
            &json!({"initial": true, "width": 402, "height": 200, "rects": []}),
            &side_by_side,
        ) else { panic!("expected applied") };
        assert_eq!((init_bounds.x, init_bounds.y), (settled.x, settled.y));

        // Folded drag to left monitor also settles inside left and unfolds there.
        let ResizeOutcome::Applied { .. } = restarted.resize(
            &rlabel,
            &json!({"width": 92, "height": 42, "rects": []}),
            &side_by_side,
        ) else { panic!("expected folded") };
        let f_before = restarted.session(&rlabel).unwrap().bounds;
        let f_mid = restarted
            .move_window_drag(&rlabel, -1000.0 - f_before.x, 260.0 - f_before.y, false, &side_by_side)
            .unwrap();
        assert_eq!(f_mid.x, -1000.0);
        let f_end = restarted
            .move_window_drag(&rlabel, 0.0, 0.0, true, &side_by_side)
            .unwrap();
        assert_eq!((f_end.x, f_end.y), (-1000.0, 260.0));
        let ResizeOutcome::Applied { bounds: unfolded, .. } = restarted.resize(
            &rlabel,
            &json!({"width": 402, "height": 200, "rects": []}),
            &side_by_side,
        ) else { panic!("expected unfolded") };
        assert!(unfolded.x >= left.work.x && unfolded.right() <= left.work.right());
    }

    #[test]
    fn geometry_keeps_windows_on_negative_and_scaled_monitors() {
        let monitors = monitors();
        // Second monitor starts at -1600; a stack must remain inside its work area.
        let rect = place_stack(&monitors, 402.0, 300.0, &[
            Rect { x: 1508.0, y: 12.0, width: 402.0, height: 300.0 },
        ]).unwrap();
        assert!(rect.x >= 0.0 && rect.x < 1920.0);
        let left = place_stack(&[monitors[1].clone()], 402.0, 300.0, &[]).unwrap();
        assert!(left.x >= -1600.0 && left.right() <= 0.0);
        let clamped = clamp_to_work(Rect { x: -9000.0, y: -50.0, width: 402.0, height: 300.0 }, &monitors);
        assert!(clamped.x >= -1600.0 && clamped.right() <= 0.0);
        assert!(clamped.y >= 0.0);
    }

    #[test]
    fn enter_inserts_a_newline_and_never_sends_during_ime_composition() {
        assert_eq!(enter_action(true, false, false, false, false, false, false, false), EnterAction::Newline);
        assert_eq!(enter_action(true, true, false, false, false, false, false, false), EnterAction::Send);
        assert_eq!(enter_action(true, true, false, false, false, true, false, false), EnterAction::Newline);
        assert_eq!(enter_action(true, true, false, false, false, false, true, false), EnterAction::Newline);
        assert_eq!(enter_action(true, true, true, false, false, false, false, false), EnterAction::Newline);
        assert_eq!(enter_action(true, false, true, false, false, false, false, true), EnterAction::Send);
        assert_eq!(enter_action(true, false, true, false, false, true, false, true), EnterAction::Newline);
        assert_eq!(enter_action(false, true, false, false, false, false, false, false), EnterAction::None);
    }

    #[test]
    fn loading_window_uses_the_latest_demo_mask_after_a_toggle() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let off = normalize_demo(&json!(false)).unwrap();
        let blocked = normalize_demo(&json!(true)).unwrap();
        let mut value = request("req-1", "Proceed?");
        value["demo"] = off.clone();
        let req = validate_request(&value).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert_eq!(store.session(&label).unwrap().render_state()["demo"]["active"], false);
        // The page load is delayed while the cockpit switches Demo on. The
        // render state read at page-load time must see the latest mask.
        store.set_demo(&label, blocked.clone());
        let rendered = store.session(&label).unwrap().render_state();
        assert_eq!(rendered["demo"]["active"], true);
        assert_eq!(rendered["demo"]["blocked"], true);
        assert_eq!(
            window_title_for_show(Some("SampleAgent"), Some(&blocked)),
            "ORRERY"
        );
        assert_eq!(
            window_title_for_show(Some("SampleAgent"), Some(&off)),
            "SampleAgent"
        );
        assert_eq!(window_title_for_show(None, None), "ORRERY");
        // A new request created during the ON transition with no mask also
        // inherits the active mask instead of starting unmasked.
        let effective = effective_demo_for_show(None, Some(&blocked)).unwrap();
        assert_eq!(effective["blocked"], true);
        let full = normalize_demo(&json!({
            "active": true, "blocked": false, "users": ["sampleuser"],
            "hosts": ["examplehost"], "words": [], "hideLocations": false
        }))
        .unwrap();
        let effective = effective_demo_for_show(Some(&full), Some(&blocked)).unwrap();
        assert_eq!(effective["blocked"], false);
        assert_eq!(effective["users"][0], "sampleuser");
    }

    #[test]
    fn request_id_and_session_validation_are_strict() {
        assert!(valid_request_id("abc-123_x.y:z"));
        assert!(!valid_request_id("a/b"));
        assert!(valid_session("Agent_1-2"));
        assert!(!valid_session("Agent Name"));
        assert!(valid_file_path("/example/a b"));
        assert!(valid_file_path(r"C:\Example\a b.txt"));
        assert!(!valid_file_path(r"C:\Example\..\b"));
        assert!(!valid_file_path("//server/share/a"));
    }

    #[test]
    fn render_batch_includes_sync_request_id_for_every_item() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let first_id = "s00000000000000000000000000000001";
        let second_id = "s00000000000000000000000000000002";
        let mut first = request(first_id, "Approval pending?");
        first["items"][0]["id"] = json!(first_id);
        first["sync"] = json!(json!({
            "key": {"origin_instance": "lab", "request_id": "hw-0123456789abcdef", "sender_id": 1},
            "revision": 1
        }).to_string());
        let mut second = request(second_id, "Second approval?");
        second["items"][0]["id"] = json!(second_id);
        second["sync"] = json!(json!({
            "key": {"origin_instance": "lab", "request_id": "hw-fedcba9876543210", "sender_id": 1},
            "revision": 2
        }).to_string());
        let url = "http://127.0.0.1:8791/sticker-win/index.html".to_owned();
        let BeginShow::Created { label, .. } = store
            .begin_show(validate_request(&first).unwrap(), url.clone(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        store
            .begin_show(validate_request(&second).unwrap(), url, &monitors)
            .unwrap();
        let rendered = store.session(&label).unwrap().render_state();
        let items = rendered["items"].as_array().unwrap();
        assert_eq!(items.len(), 2);
        let ids: Vec<&str> = items
            .iter()
            .filter_map(|item| item["sync"]["key"]["request_id"].as_str())
            .collect();
        assert!(ids.contains(&"hw-0123456789abcdef"));
        assert!(ids.contains(&"hw-fedcba9876543210"));
    }
}
