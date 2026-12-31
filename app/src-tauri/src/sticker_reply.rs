//! Reply traffic is separate from the navigation-only datagram. Only the
//! bundled native editor may submit a draft, and only to the main cockpit.
use std::collections::BTreeMap;
use std::io::{self, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::Path;
use std::sync::{mpsc, Mutex, MutexGuard, PoisonError};
use std::time::Duration;

use serde_json::Value;
use tauri::{AppHandle, Listener, Manager};

pub(super) fn from_editor(socket: &UnixStream, editor: &Path) -> bool {
    let mut pid: libc::pid_t = 0;
    let mut size = std::mem::size_of_val(&pid) as libc::socklen_t;
    let mut buf = [0u8; 4096];
    // SAFETY: pid, size and buf are writable for the supplied lengths.
    let len = unsafe {
        if libc::getsockopt(
            socket.as_raw_fd(),
            libc::SOL_LOCAL,
            libc::LOCAL_PEERPID,
            (&mut pid as *mut libc::pid_t).cast(),
            &mut size,
        ) != 0
            || pid <= 0
        {
            return false;
        }
        libc::proc_pidpath(pid, buf.as_mut_ptr().cast(), buf.len() as u32)
    };
    len > 0 && buf[..len as usize] == *editor.as_os_str().as_encoded_bytes()
}

/// Up to five files that a person chose on the sticker.
fn valid_files(files: &Value) -> bool {
    files.as_array().is_some_and(|files| {
        files.len() <= 5
            && files.iter().all(|f| {
                f.as_object().is_some_and(|o| o.len() == 2)
                    && f["sourceVersion"].as_str().is_some_and(|s| {
                        s.len() <= 120
                            && s.split(':').count() == 5
                            && s.split(':').all(|n| n.parse::<i128>().is_ok())
                    })
                    && f["path"].as_str().is_some_and(|p| {
                        p.starts_with('/')
                            && !p.starts_with("//")
                            && !p.chars().any(char::is_control)
                    })
            })
    })
}

fn request(bytes: &[u8]) -> Option<(String, Value)> {
    let mut v: Value = serde_json::from_slice(bytes).ok()?;
    let nonce = v.as_object_mut()?.remove("nonce")?.as_str()?.to_owned();
    if nonce.len() != 32 || !nonce.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    if let Some(sync) = v.get("sync") {
        match v["action"].as_str()? {
            "check" if v.as_object()?.len() == 2 => (),
            "reply" | "dismiss" if v.as_object()?.len() == 3 && v["operation_id"].as_str()?.len() == 36 => (),
            _ => return None,
        }
        super::sticker_model::parse_sync(sync.as_str()?)?;
        return Some((format!("sticker-ack-{nonce}"), v));
    }
    // Asks whether an Obsidian vault here holds a sticker's file, or opens it there.
    if let Some(note) = v.get("note") {
        let path = note.as_str()?;
        v["open"].as_bool()?;
        if v.as_object()?.len() != 2 || path.len() > 4096 || !path.starts_with('/')
            || !path.to_ascii_lowercase().ends_with(".md") || path.chars().any(char::is_control)
        {
            return None;
        }
        return Some((format!("sticker-ack-{nonce}"), v));
    }
    // Only the bundled editor can send the local file bound to its card.
    if let Some(file) = v.get("file") {
        let path = file.as_str()?;
        if let Some(session) = v.get("session") {
            let dest = serde_json::json!({"session":session});
            super::sticker_link::destination(&serde_json::to_vec(&dest).ok()?)?;
        }
        if let Some(id) = v.get("senderId") {
            id.as_str()?.parse::<i64>().ok()?;
        }
        return (v.as_object()?.keys().all(|k| matches!(k.as_str(), "file" | "open" | "session" | "senderId"))
            && v["open"] == "preview"
            && path.starts_with('/') && super::sticker_model::valid_file_path(path))
            .then(|| (format!("sticker-ack-{nonce}"), v));
    }
    // Asks for the file of a sticker from another computer, or opens it in the cockpit.
    if let Some(raw) = v.get("attachment") {
        v["open"].as_bool()?;
        super::sticker_model::parse_sync(raw.as_str()?)?;
        return (v.as_object()?.len() == 3
            && super::sticker_model::valid_peer_sender(v.get("peerSender")?.as_str()?))
            .then(|| (format!("sticker-ack-{nonce}"), v));
    }
    if let Some(peer) = v.get("peerSender") {
        let id = v.get("requestId")?.as_str()?.strip_prefix('s')?;
        if id.len() != 32 || !id.bytes().all(|b| b.is_ascii_hexdigit())
            || !super::sticker_model::valid_peer_sender(peer.as_str()?)
            || v.get("question")?.as_str()?.len() > 1024
        {
            return None;
        }
        let size = v.as_object()?.len();
        if size != 3 && (size != 6 || v.get("pin")?.as_str()?.is_empty()
            || v.get("text")?.as_str()?.len() > 32768 || !valid_files(v.get("files")?))
        {
            return None;
        }
        return Some((format!("sticker-ack-{nonce}"), v));
    }
    let dest = serde_json::json!({"session": v.get("session")?});
    super::sticker_link::destination(&serde_json::to_vec(&dest).ok()?)?;
    if v != dest {
        let fields = v.as_object()?;
        if fields.len() != 5
            || v.get("pin")?.as_str()?.is_empty()
            || v.get("text")?.as_str()?.len() > 32768
            || v.get("question")?.as_str()?.len() > 1024
        {
            return None;
        }
        if !valid_files(v.get("files")?) {
            return None;
        }
    }
    Some((format!("sticker-ack-{nonce}"), v))
}

fn trace_sync(tag: &str, action: &str, stage: &str, result: &str, ms: u128) {
    eprintln!(
        "[orrery sticker] {}",
        serde_json::json!({
            "stage": stage,
            "key": Value::Null,
            "tag": tag,
            "action": action,
            "result": result,
            "ms": ms,
        })
    );
}

// Tauri queues a new event listener while its table is busy and drops any
// event that arrives first. Two requests from one helper start together, so
// a new card's answer was sometimes lost. Register each request here instead.
static WAITING: Mutex<BTreeMap<String, mpsc::Sender<String>>> = Mutex::new(BTreeMap::new());

fn waiting() -> MutexGuard<'static, BTreeMap<String, mpsc::Sender<String>>> {
    WAITING.lock().unwrap_or_else(PoisonError::into_inner)
}

/// A late or repeated answer has no request left and is ignored.
pub fn answer(ack: &str, result: String) {
    let sender = waiting().remove(ack);
    if let Some(sender) = sender {
        let _ = sender.send(result);
    }
}

fn handle(app: &AppHandle, mut stream: UnixStream) -> Option<()> {
    stream.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    let mut bytes = Vec::new();
    (&mut stream).take(65537).read_to_end(&mut bytes).ok()?;
    if bytes.len() > 65536 {
        return None;
    }
    let (ack, body) = request(&bytes)?;
    let sync_trace = body.get("sync").is_some().then(|| {
        let action = body["action"].as_str().unwrap_or("").to_owned();
        let tag: String = ack
            .strip_prefix("sticker-ack-")
            .unwrap_or("")
            .chars()
            .take(8)
            .collect::<String>()
            .to_ascii_lowercase();
        (tag, action, std::time::Instant::now())
    });
    let main = app.get_webview_window("main")?;
    if main.url().ok()?.as_str() != super::BACKEND_URL {
        return None;
    }
    let (tx, rx) = mpsc::channel();
    waiting().insert(ack.clone(), tx.clone());
    // A cockpit older than the sticker_answer command replies with an event.
    let listener = app.once(ack.clone(), move |event| {
        let _ = tx.send(event.payload().to_owned());
    });
    // No event listener accepts drafts. Only the checked native stream can
    // invoke this entry point. Serialize the entire object as a JSON literal.
    let script = format!("window.orreryStickerRequest?.({body},'{ack}')");
    let eval_result = main.eval(&script);
    let result = match eval_result {
        Ok(()) => {
            if let Some((ref tag, ref action, started)) = sync_trace {
                trace_sync(tag, action, "reply-eval", "ok", started.elapsed().as_millis());
            }
            match rx.recv_timeout(Duration::from_secs(30)) {
                Ok(payload) => {
                    if let Some((ref tag, ref action, started)) = sync_trace {
                        trace_sync(tag, action, "reply-recv", "ok", started.elapsed().as_millis());
                    }
                    Some(payload)
                }
                Err(err) => {
                    if let Some((ref tag, ref action, started)) = sync_trace {
                        let reason = match err {
                            mpsc::RecvTimeoutError::Timeout => "timeout",
                            mpsc::RecvTimeoutError::Disconnected => "disconnected",
                        };
                        trace_sync(tag, action, "reply-recv", reason, started.elapsed().as_millis());
                    }
                    None
                }
            }
        }
        Err(_) => {
            if let Some((ref tag, ref action, started)) = sync_trace {
                trace_sync(tag, action, "reply-eval", "err", started.elapsed().as_millis());
            }
            None
        }
    };
    app.unlisten(listener);
    waiting().remove(&ack);
    let result = result?;
    if serde_json::from_str::<Value>(&result).is_ok_and(|v| v["status"] == "ready" && v["pin"].is_string()) {
        super::sticker_voice::remember_editor(&stream);
    }
    let written = stream.write_all(result.as_bytes());
    if let Some((ref tag, ref action, started)) = sync_trace {
        trace_sync(
            tag,
            action,
            "reply-write",
            if written.is_ok() { "ok" } else { "err" },
            started.elapsed().as_millis(),
        );
    }
    written.ok()
}

pub fn start(app: &AppHandle, dir: &Path) -> io::Result<()> {
    let editor = std::env::current_exe()?
        .parent()
        .and_then(Path::parent)
        .ok_or_else(|| io::Error::other("missing app Contents directory"))?
        .join("Helpers/Annotations.app/Contents/MacOS/orrery-annotate");
    let _ = super::sticker_voice::start(app,dir,editor.clone());
    let path = super::sticker_link::socket_path(dir, "reply")?;
    let socket = UnixListener::bind(&path)?;
    let handle_app = app.clone();
    std::thread::Builder::new()
        .name("sticker-reply".into())
        .spawn(move || {
            for client in socket.incoming() {
                let stream = match client {
                    Ok(client) => client,
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(_) => break,
                };
                if from_editor(&stream, &editor) {
                    let app = handle_app.clone();
                    let _ = std::thread::Builder::new().spawn(move || {
                        handle(&app, stream);
                    });
                }
            }
        })?;
    struct ReplySocket {
        _path: super::sticker_link::SocketPath,
    }
    app.manage(ReplySocket {
        _path: super::sticker_link::SocketPath(path),
    });
    Ok(())
}

// Wait for verified registration before restoring synchronized cards.
pub fn reconcile(app: &AppHandle, key: Option<String>) -> io::Result<()> {
    let restore_editor = std::env::current_exe()?
        .parent().and_then(Path::parent)
        .ok_or_else(|| io::Error::other("missing app Contents directory"))?
        .join("Helpers/Annotations.app/Contents/MacOS/orrery-annotate");
    // Run directory discovery and child reaping off the app startup thread.
    let state = app
        .path()
        .app_data_dir()
        .map_err(io::Error::other)?
        .join("StickerState");
    std::thread::Builder::new()
        .name("sticker-restore".into())
        .spawn(move || {
            let Ok(files) = std::fs::read_dir(state) else {
                return;
            };
            for entry in files.flatten() {
                let name = entry.file_name();
                let Some(id) = name
                    .to_str()
                    .and_then(|s| s.strip_suffix(".pending"))
                    .and_then(|s| s.parse::<u32>().ok())
                else {
                    continue;
                };
                match std::process::Command::new(&restore_editor)
                    .arg("restore-stickers")
                    .arg(id.to_string())
                    .stdin(std::process::Stdio::piped())
                    .stdout(std::process::Stdio::null())
                    .spawn()
                {
                    Ok(mut child) => {
                        if let Some(mut input) = child.stdin.take() {
                            if let Some(raw) = &key {
                                let _ = input.write_all(raw.as_bytes());
                            }
                        }
                        std::thread::spawn(move || {
                            let _ = child.wait();
                        });
                    }
                    Err(err) => eprintln!("Cannot restore stickers: {err}"),
                }
            }
        })?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_expected_peer_can_reply() {
        let dir = std::env::temp_dir().join(format!("reply-{}", std::process::id()));
        let path = super::super::sticker_link::socket_path(&dir, "reply").unwrap();
        let listener = UnixListener::bind(&path).unwrap();
        let _peer = UnixStream::connect(&path).unwrap();
        let (socket, _) = listener.accept().unwrap();
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(dir).unwrap();
        assert!(from_editor(&socket, &std::env::current_exe().unwrap()));
        assert!(!from_editor(&socket, Path::new("/Applications/other")));
    }

    #[test]
    fn simultaneous_requests_all_get_their_own_answer() {
        for round in 0..500 {
            let start = std::sync::Barrier::new(4);
            std::thread::scope(|scope| {
                for n in 0..4 {
                    let start = &start;
                    scope.spawn(move || {
                        let ack = format!("test-{round}-{n}");
                        let (tx, rx) = mpsc::channel();
                        start.wait();
                        waiting().insert(ack.clone(), tx);
                        answer(&ack, ack.clone());
                        assert_eq!(rx.try_recv().as_ref(), Ok(&ack));
                        answer(&ack, "late".into());
                        assert!(rx.try_recv().is_err());
                    });
                }
            });
        }
    }

    #[test]
    fn strict_envelope() {
        let mut data =
            serde_json::json!({"nonce":"12345678123456781234567812345678","session":"Agent"});
        let valid = |d: &Value| request(&serde_json::to_vec(d).unwrap()).is_some();
        let mut peer = serde_json::json!({"nonce":data["nonce"],"peerSender":"Agent@lab",
            "requestId":"s12345678123456781234567812345678","question":"Review?"});
        assert!(valid(&peer));
        peer["pin"] = "key".into();
        peer["text"] = "Yes".into();
        peer["files"] = serde_json::json!([]);
        assert!(valid(&peer));
        peer["files"] = serde_json::json!(["sample"]);
        assert!(!valid(&peer));
        let file = serde_json::json!({"path":"/tmp/a b","sourceVersion":"1:2:3:4:5"});
        peer["files"] = serde_json::json!([file]);
        assert!(valid(&peer));
        peer["files"] = serde_json::json!(vec![file; 6]);
        assert!(!valid(&peer));
        let mut local = serde_json::json!({"nonce":data["nonce"],"file":"/work/chart.png","open":"preview"});
        assert!(valid(&local));
        local["session"] = "Example".into();
        local["senderId"] = "7".into();
        assert!(valid(&local));
        local["file"] = "/work/../other".into();
        assert!(!valid(&local));
        let mut note = serde_json::json!({"nonce":data["nonce"],"note":"/vault/会議 メモ.md","open":false});
        assert!(valid(&note));
        note["note"] = "/vault/picture.png".into();
        assert!(!valid(&note));
        note["note"] = "obsidian://open.md".into();
        assert!(!valid(&note));
        let mut file = serde_json::json!({"nonce":data["nonce"],"peerSender":"Agent@lab","open":true,
            "attachment":r#"{"key":{"origin_instance":"lab","sender_id":7,"request_id":"one"},"revision":3}"#});
        assert!(valid(&file));
        file["path"] = "/tmp/example".into();
        assert!(!valid(&file));
        assert!(valid(&data));
        data["files"] = serde_json::json!([{"path":"/tmp/a b","sourceVersion":"1:2:3:4:5"}]);
        data["pin"] = "key".into();
        data["text"] = "a' ); //".into();
        data["question"] = "A?".into();
        assert!(valid(&data));
        data["files"][0]["path"] = "file:///foo".into();
        assert!(!valid(&data));
        data["files"] = serde_json::json!([{"path":"/tmp/example"}]);
        assert!(!valid(&data));
        data["files"] = serde_json::json!([]);
        data["force"] = true.into();
        assert!(!valid(&data));
    }
}
