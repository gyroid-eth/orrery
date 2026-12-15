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
    "qwen", "alibaba", "glm", "zai", "opencode-go", "thinking-machines", "hermes",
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

fn valid_forwarded_from(value: &str) -> bool {
    let mut parts = value.splitn(2, '@');
    let (Some(agent), Some(machine)) = (parts.next(), parts.next()) else {
        return false;
    };
    valid_session(agent)
        && !machine.is_empty()
        && machine.len() <= 64
        && machine
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.-".contains(&b))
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
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShowRequest {
    pub request_id: String,
    pub agent: Option<String>,
    pub provider: Option<String>,
    pub seconds: u64,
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
        "color", "eventID", "eventTime",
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
    Ok(StickerItem {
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
    let seconds = object
        .get("seconds")
        .and_then(Value::as_u64)
        .filter(|seconds| (1..=600).contains(seconds))
        .ok_or("sticker seconds must be 1 to 600")?;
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
        Some(value) if value.is_object() => Some(value.clone()),
        Some(_) => return Err("demo must be an object".to_owned()),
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
    Ok(ShowRequest {
        request_id,
        agent: agent.map(str::to_owned),
        provider: provider.map(str::to_owned),
        seconds,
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
    for monitor in ordered {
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
    Err("no room for another sticker stack on this display".to_owned())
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
pub struct Destination {
    pub session: String,
    pub event_id: Option<String>,
    pub event_time: Option<String>,
}

impl Destination {
    pub fn to_json(&self) -> Value {
        let mut object = serde_json::Map::new();
        object.insert("session".to_owned(), Value::String(self.session.clone()));
        if let (Some(id), Some(time)) = (&self.event_id, &self.event_time) {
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

pub struct StickerSession {
    pub request_id: String,
    pub label: String,
    pub url: String,
    pub stack_width: f64,
    pub css_scale: f64,
    pub expiry_seconds: u64,
    pub unfolded_origin: Option<(f64, f64)>,
    pub agent: Option<String>,
    pub provider: Option<String>,
    pub title: String,
    pub items: Vec<StickerItem>,
    pub files: HashMap<String, Vec<PickedFile>>,
    pub sending: HashSet<String>,
    pub reply_ready: bool,
    pub cutover: bool,
    pub demo: Option<Value>,
    pub display_agent: Option<String>,
    pub attachments_enabled: bool,
    pub expired: bool,
    pub has_draft: bool,
    pub shown: bool,
    pub bounds: Rect,
    pub rects: Vec<RegionRect>,
    pub drag_expanded: bool,
    pub drag_origin: Option<Rect>,
    pub drag_work: Option<Rect>,
}

impl StickerSession {
    pub fn item(&self, id: &str) -> Option<&StickerItem> {
        self.items.iter().find(|item| item.id == id)
    }

    pub fn destination(&self, id: &str) -> Option<Destination> {
        let agent = self.agent.as_ref()?;
        let item = self.item(id)?;
        let mut destination = Destination {
            session: agent.clone(),
            event_id: None,
            event_time: None,
        };
        if item.forwarded_from.is_some() {
            // A relay opens the local relay's Reader, never the peer.
            destination.event_id = None;
            destination.event_time = None;
        } else if let (Some(event_id), Some(event_time)) = (&item.event_id, &item.event_time) {
            destination.event_id = Some(event_id.clone());
            destination.event_time = Some(event_time.clone());
        }
        Some(destination)
    }

    pub fn can_reply(&self, id: &str) -> Result<(), String> {
        if self.cutover {
            return Err("cutover".to_owned());
        }
        if !self.reply_ready {
            return Err("unavailable".to_owned());
        }
        let item = self.item(id).ok_or_else(|| "invalid".to_owned())?;
        if item.forwarded() {
            return Err("invalid".to_owned());
        }
        if self.sending.contains(id) {
            return Err("busy".to_owned());
        }
        Ok(())
    }

    pub fn render_state(&self) -> Value {
        let items: Vec<Value> = self
            .items
            .iter()
            .map(|item| {
                let files: Vec<Value> = self
                    .files
                    .get(&item.id)
                    .map(|files| files.iter().map(PickedFile::to_json).collect())
                    .unwrap_or_default();
                let mut value = item.to_json();
                if let Some(object) = value.as_object_mut() {
                    object.insert(
                        "replyReady".to_owned(),
                        Value::Bool(self.reply_ready && !self.cutover && !item.forwarded()),
                    );
                    object.insert("needsCutover".to_owned(), Value::Bool(self.cutover && !item.forwarded()));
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
            "requestId": self.request_id,
            "agent": self.agent.clone().unwrap_or_else(|| "Peer Mail".to_owned()),
            "displayAgent": self.display_agent.clone().or_else(|| self.agent.clone()).unwrap_or_else(|| "Peer Mail".to_owned()),
            "attachmentsEnabled": self.attachments_enabled,
            "provider": self.provider,
            "title": self.title,
            "readerAvailable": self.agent.is_some(),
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
    Created { label: String, bounds: Rect },
    Duplicate { label: String },
}

#[derive(Debug, Clone, PartialEq)]
pub enum ResizeOutcome {
    Applied { bounds: Rect, rects: Vec<RegionRect>, initial: bool },
    Rejected(String),
    UnknownWindow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CloseOutcome {
    Removed { remaining: usize },
    Finished { request_id: String, reason: String },
    UnknownWindow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReplyAttempt {
    pub request_id: String,
    pub text: String,
    pub files: Vec<PickedFile>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReplyFinish {
    pub request_id: String,
    pub status: String,
    pub clear_files: bool,
    pub should_finish: bool,
}

pub struct StickerStore {
    next_id: u64,
    sessions: HashMap<String, StickerSession>,
    requests: HashMap<String, String>,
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
        }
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
        let width = MAX_WIDTH.min(
            monitors
                .iter()
                .filter(|monitor| monitor.primary)
                .map(|monitor| monitor.work.width)
                .next()
                .unwrap_or(MAX_WIDTH),
        );
        if width < MIN_WIDTH {
            return Err("display too narrow for stickers".to_owned());
        }
        let existing: Vec<Rect> = self.sessions.values().map(|session| session.bounds).collect();
        let bounds = place_stack(monitors, width, INITIAL_STACK_HEIGHT, &existing)?;
        self.next_id = self.next_id.wrapping_add(1);
        let label = format!("sticker-{:x}", self.next_id);
        let title = request
            .title
            .as_deref()
            .filter(|title| !title.trim().is_empty())
            .unwrap_or("ORRERY")
            .to_owned();
        let session = StickerSession {
            request_id: request.request_id.clone(),
            label: label.clone(),
            url,
            stack_width: bounds.width,
            css_scale: 1.0,
            expiry_seconds: request.seconds,
            unfolded_origin: None,
            agent: request.agent,
            provider: request.provider,
            title,
            items: request.items,
            files: HashMap::new(),
            sending: HashSet::new(),
            reply_ready: request.reply_ready,
            cutover: request.cutover,
            demo: request.demo,
            display_agent: request.display_agent,
            attachments_enabled: request.attachments_enabled,
            expired: false,
            has_draft: false,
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
        };
        self.requests.insert(request.request_id, label.clone());
        self.sessions.insert(label.clone(), session);
        Ok(BeginShow::Created { label, bounds })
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
        if initial {
            let probe = Rect {
                x: session.bounds.x,
                y: session.bounds.y,
                width,
                height,
            };
            if let Some(work) = monitor_for(
                monitors,
                probe.x + probe.width / 2.0,
                probe.y + probe.height / 2.0,
            )
            .map(|monitor| monitor.work)
            {
                if height > work.height + 0.5 {
                    return ResizeOutcome::Rejected(
                        "Not enough room for the sticker questions on this display".to_owned(),
                    );
                }
            }
        }
        let explicit_origin = matches!(
            (number("globalX"), number("globalY")),
            (Some(_), Some(_))
        );
        let was_folded = session.stack_width <= 100.0;
        let folded = width_css <= 100.0;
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
                if let Some((saved_x, saved_y)) = saved_origin {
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
        if initial && !explicit_origin {
            // The provisional placement was computed before the WebView told
            // us its devicePixelRatio. Re-run the slot placement with the real
            // logical size so the window stays at the top-right and stacked
            // windows keep avoiding each other.
            let reserved = raw_height.max(INITIAL_STACK_HEIGHT) * k;
            if let Ok(placed) = place_stack(monitors, width, reserved, &existing) {
                base.x = placed.x;
                base.y = placed.y;
            }
        }
        let mut bounds = clamp_to_work(base, monitors);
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
        if folded {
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
        ResizeOutcome::Applied {
            bounds: session.bounds,
            rects: session.rects.clone(),
            initial,
        }
    }

    pub fn move_window(
        &mut self,
        label: &str,
        dx: f64,
        dy: f64,
        monitors: &[Monitor],
    ) -> Option<Rect> {
        let session = self.sessions.get_mut(label)?;
        let k = session.css_scale;
        let base = Rect {
            x: session.bounds.x + dx * k,
            y: session.bounds.y + dy * k,
            ..session.bounds
        };
        session.bounds = clamp_to_work(base, monitors);
        if session.stack_width > 100.0 {
            session.unfolded_origin = Some((session.bounds.x, session.bounds.y));
        }
        Some(session.bounds)
    }

    pub fn set_demo(&mut self, label: &str, demo: Value) {
        if let Some(session) = self.sessions.get_mut(label) {
            session.demo = Some(demo);
        }
    }

    pub fn mark_shown(&mut self, label: &str) {
        if let Some(session) = self.sessions.get_mut(label) {
            session.shown = true;
        }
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
            let request_id = session.request_id.clone();
            self.requests.remove(&request_id);
            self.sessions.remove(label);
            return CloseOutcome::Finished { request_id, reason: "dismissed".to_owned() };
        };
        if !session.items.iter().any(|item| item.id == id) {
            return CloseOutcome::Removed {
                remaining: session.items.len(),
            };
        }
        let remaining = session.items.len() - 1;
        if remaining == 0 {
            let request_id = session.request_id.clone();
            self.requests.remove(&request_id);
            self.sessions.remove(label);
            CloseOutcome::Finished { request_id, reason: "dismissed".to_owned() }
        } else {
            let session = self.sessions.get_mut(label).expect("session still present");
            session.items.retain(|item| item.id != id);
            session.files.remove(id);
            session.sending.remove(id);
            CloseOutcome::Removed { remaining }
        }
    }

    pub fn finish(&mut self, label: &str, _reason: &str) -> Option<String> {
        let session = self.sessions.remove(label)?;
        self.requests.remove(&session.request_id);
        Some(session.request_id)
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
        session.sending.insert(id.to_owned());
        Ok(ReplyAttempt {
            request_id: session.request_id.clone(),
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
            request_id: session.request_id.clone(),
            status: status.to_owned(),
            clear_files,
            should_finish: session.expired && !session.has_draft,
        })
    }

    #[allow(dead_code)]
    pub fn add_files(&mut self, label: &str, id: &str, picked: Vec<PickedFile>) -> Result<Vec<PickedFile>, String> {
        let session = self.sessions.get_mut(label).ok_or("unavailable")?;
        if session.item(id).is_none() {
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

    pub fn set_draft(&mut self, label: &str, has_draft: bool) -> bool {
        let Some(session) = self.sessions.get_mut(label) else {
            return false;
        };
        session.has_draft = has_draft;
        session.expired && !has_draft
    }

    pub fn mark_expired(&mut self, label: &str) -> bool {
        let Some(session) = self.sessions.get_mut(label) else {
            return false;
        };
        session.expired = true;
        !session.has_draft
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
        bad["seconds"] = json!(0);
        assert!(validate_request(&bad).is_err());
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
    fn forwarded_and_peer_stickers_cannot_reply_or_open_a_local_reader() {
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
        assert_eq!(store.destination(&label, "q1").unwrap().session, "SampleAgent");
        let peer = validate_request(&json!({
            "requestId": "peer-1", "seconds": 300,
            "items": [{"id": "peer", "text": "Review?", "forwardedFrom": "Peer@lab"}]
        }))
        .unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(peer, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert!(store.destination(&label, "peer").is_none());
        assert_eq!(store.begin_reply(&label, "peer", "Hello"), Err("invalid".to_owned()));
    }

    #[test]
    fn expiry_waits_for_a_draft_and_does_not_approve() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, .. } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        assert!(!store.set_draft(&label, true));
        assert!(!store.mark_expired(&label));
        assert!(store.session(&label).is_some());
        assert!(store.set_draft(&label, false));
        assert_eq!(store.finish(&label, "expired"), Some("req-1".to_owned()));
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
        assert_eq!(state["agent"], "SampleAgent");
        assert_eq!(state["displayAgent"], "****** Agent");
        assert_eq!(state["attachmentsEnabled"], false);
        assert_eq!(state["demo"]["hideLocations"], true);
        assert_eq!(state["items"][0]["text"], "Can Secret be shown?");
        assert_eq!(session.destination("q1").unwrap().session, "SampleAgent");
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
    fn resize_clamps_and_builds_region_rects() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, bounds } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let resized = store.resize(&label, &json!({
            "initial": true,
            "width": 402,
            "height": 200,
            "globalX": bounds.x,
            "globalY": bounds.y,
            "rects": [
                {"id": "header", "kind": "header", "x": 0, "y": 0, "w": 402, "h": 42, "radius": 15},
                {"id": "q1", "kind": "card", "x": 0, "y": 45, "w": 402, "h": 155, "radius": 15}
            ]
        }), &monitors);
        let ResizeOutcome::Applied { bounds, rects, initial } = resized else { panic!("expected applied") };
        assert!(initial);
        assert_eq!(bounds.height, 200.0);
        assert_eq!(rects.len(), 2);
        assert!(store.session(&label).unwrap().shown);
        // An off-screen or oversized request is clamped back into the display.
        let ResizeOutcome::Applied { bounds, .. } = store.resize(&label, &json!({
            "width": 999, "height": 9999, "globalX": 99999, "globalY": -500,
            "rects": []
        }), &monitors) else { panic!("expected applied") };
        assert_eq!(bounds.width, MAX_WIDTH);
        assert!(bounds.height <= 1040.0);
        assert!(bounds.x + bounds.width <= 1920.0);
        assert!(bounds.y >= 0.0);
    }

    #[test]
    fn drag_expands_to_the_work_area_and_restores_on_resize() {
        let mut store = StickerStore::new();
        let monitors = monitors();
        let req = validate_request(&request("req-1", "Proceed?")).unwrap();
        let BeginShow::Created { label, bounds } = store
            .begin_show(req, "http://127.0.0.1:8791/sticker-win/index.html".to_owned(), &monitors)
            .unwrap()
        else { panic!("expected created") };
        let (work, origin) = store.begin_drag(&label, &monitors).unwrap();
        assert_eq!(origin, bounds);
        assert_eq!(work, monitors[0].work);
        assert!(store.session(&label).unwrap().drag_expanded);
        store.end_drag(&label);
        let ResizeOutcome::Applied { bounds: restored, .. } = store.resize(
            &label,
            &json!({"width": 402, "height": 220, "globalX": 100.0, "globalY": 80.0, "rects": []}),
            &monitors,
        ) else { panic!("expected applied") };
        assert_eq!(restored.x, 100.0);
        assert_eq!(restored.y, 80.0);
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
}
