//! A click may select a Reader conversation, never a URL or a command.
//! The helper addresses the running app's PID, so no custom scheme is needed.
use std::fs::{self, DirBuilder};
use std::io;
use std::os::unix::fs::{DirBuilderExt, FileTypeExt, PermissionsExt};
use std::os::unix::net::UnixDatagram;
use std::path::{Path, PathBuf};

use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager};

const LIMIT: usize = 512;

pub(super) fn destination(bytes: &[u8]) -> Option<Value> {
    if bytes.len() > LIMIT {
        return None;
    }
    let value: Value = serde_json::from_slice(bytes).ok()?;
    let fields = value.as_object()?;
    if let Some(peer) = fields.get("peerSender") {
        let sender = peer.as_str()?;
        return (fields.len() == 1 && super::sticker_model::valid_peer_sender(sender))
            .then_some(value);
    }
    let session = fields.get("session")?.as_str()?;
    if session.is_empty()
        || session.len() > 32
        || !session
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
        || fields
            .keys()
            .any(|k| !matches!(k.as_str(), "session" | "eventID" | "eventTime"))
    {
        return None;
    }
    if let Some(id) = fields.get("eventID") {
        let id = id.as_str()?;
        if !fields.contains_key("eventTime")
            || id.is_empty()
            || id.len() > 160
            || !id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
        {
            return None;
        }
    }
    if let Some(ts) = fields.get("eventTime") {
        let ts = ts.as_str()?;
        if !fields.contains_key("eventID")
            || !(16..=40).contains(&ts.len())
            || !ts
                .bytes()
                .all(|b| b.is_ascii_digit() || b"T:.+Z-".contains(&b))
        {
            return None;
        }
    }
    Some(value)
}

pub(super) struct SocketPath(pub(super) PathBuf);
impl Drop for SocketPath {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

pub(super) fn socket_path(dir: &Path, extension: &str) -> io::Result<PathBuf> {
    DirBuilder::new().recursive(true).mode(0o700).create(dir)?;
    let meta = fs::symlink_metadata(dir)?;
    if !meta.is_dir() || meta.permissions().mode() & 0o077 != 0 {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "Private directory required",
        ));
    }
    let path = dir.join(format!("{}.{extension}", std::process::id()));
    // Only replace a stale socket for this PID. Never remove a regular file.
    if fs::symlink_metadata(&path).is_ok_and(|m| m.file_type().is_socket()) {
        fs::remove_file(&path)?;
    }
    Ok(path)
}

fn bind(dir: &Path) -> io::Result<(UnixDatagram, SocketPath)> {
    let path = socket_path(dir, "sock")?;
    let socket = UnixDatagram::bind(&path)?;
    Ok((socket, SocketPath(path)))
}

pub fn start(app: &AppHandle) -> Result<(), Box<dyn std::error::Error>> {
    let dir = app.path().app_cache_dir()?.join("stickers");
    let (socket, path) = bind(&dir)?;
    let handle = app.clone();
    std::thread::Builder::new()
        .name("sticker-reader".into())
        .spawn(move || {
            let mut buffer = [0; LIMIT + 1];
            loop {
                let size = match socket.recv(&mut buffer) {
                    Ok(size) => size,
                    Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                    Err(_) => break,
                };
                let Some(target) = destination(&buffer[..size]) else {
                    continue;
                };
                let Some(window) = handle.get_webview_window("main") else {
                    continue;
                };
                if !window
                    .url()
                    .is_ok_and(|url| url.as_str() == super::BACKEND_URL)
                {
                    continue;
                }
                // Dispatch does not imply that Reader is enabled or the
                // requested agent exists. Only the cockpit can decide to focus.
                let _ = handle.emit_to("main", "orrery://sticker-reader", target);
            }
        })?;
    app.manage(path);
    if let Err(err) = super::sticker_reply::start(app, &dir) {
        eprintln!("Sticker replies unavailable: {err}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exclusive_reader_destinations() {
        assert!(destination(br#"{"peerSender":"Agent@lab"}"#).is_some());
        assert!(destination(br#"{"session":"Agent_1"}"#).is_some());
        for bad in [
            r#"{"session":"file:///tmp/test"}"#,
            r#"{"session":"Agent","command":"open"}"#,
            r#"{"peerSender":"Agent@lab","session":"Agent"}"#,
            r#"{"peerSender":"Agent@lab","eventID":"42"}"#,
            r#"{"peerSender":"Agent"}"#,
            r#"{"peerSender":"Agent@@lab"}"#,
            r#"{"session":"Agent","eventTime":"2026-01-02T12:00:00Z"}"#,
            r#"{"session":"Agent","eventID":"a/b"}"#,
            r#"{"session":"Agent","eventID":1}"#,
            r#"{"session":"Agent","eventID":"42"}"#,
            r#"{"session":"Agent","eventID":"x","eventTime":"y"}"#,
        ] {
            assert!(destination(bad.as_bytes()).is_none());
        }
        assert!(destination(&[0; LIMIT + 1]).is_none());
    }

    #[test]
    fn private_datagram_roundtrip() {
        let dir = std::env::temp_dir().join(format!("sticker-{}", std::process::id()));
        let (socket, path) = bind(&dir).unwrap();
        let msg = br#"{"session":"Agent","eventID":"100","eventTime":"2026-01-02T12:00:00Z"}"#;
        UnixDatagram::unbound()
            .unwrap()
            .send_to(msg, &path.0)
            .unwrap();
        let mut bytes = [0; LIMIT + 1];
        let size = socket.recv(&mut bytes).unwrap();
        assert_eq!(destination(&bytes[..size]).unwrap()["eventID"], "100");
        drop(path);
        fs::remove_dir(dir).unwrap();
    }
}
