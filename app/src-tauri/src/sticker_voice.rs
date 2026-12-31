//! One local microphone stream per authenticated editor connection.
//! No URL, headers, credentials or recognition commands come from the client.
use super::backend_sidecar::OWNED;
use serde_json::{json, Value};
use std::{
    io::{self, BufRead, BufReader, Read, Write},
    net::TcpStream,
    os::{
        fd::AsRawFd,
        unix::net::{UnixListener, UnixStream},
    },
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::Ordering,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager};
use tungstenite::{client::IntoClientRequest, protocol::WebSocketConfig, Message};

const OFF: &str = "Voice unavailable. Check Cockpit.";
const TIME: &str = "Voice timed out. Try again.";
type Result<T> = std::result::Result<T, &'static str>;

// Stickers can be handed off to a persistent helper for this display. Bind to
// the same process (including PID version) that actually resolved a reply pin.
static EDITORS: std::sync::Mutex<Vec<[u32; 8]>> = std::sync::Mutex::new(Vec::new());
fn identity(socket: &UnixStream) -> Option<[u32; 8]> {
    let mut token = [0u32; 8];
    let mut length = std::mem::size_of_val(&token) as libc::socklen_t;
    // SAFETY: LOCAL_PEERTOKEN returns one audit_token_t, eight 32-bit fields.
    let rc = unsafe {
        libc::getsockopt(
            socket.as_raw_fd(),
            libc::SOL_LOCAL,
            0x006,
            token.as_mut_ptr().cast(),
            &mut length,
        )
    };
    (rc == 0 && length == 32).then_some(token)
}
pub(super) fn remember_editor(socket: &UnixStream) {
    if let (Some(token), Ok(mut known)) = (identity(socket), EDITORS.lock()) {
        if !known.contains(&token) {
            if known.len() >= 64 {
                known.remove(0);
            }
            known.push(token);
        }
    }
}
fn editor_peer(s: &UnixStream, path: &Path) -> bool {
    unsafe extern "C" {
        fn csops(pid: i32, op: u32, addr: *mut u8, size: usize) -> i32;
    }
    let mut pid = 0i32;
    let mut len = 4;
    let (mut uid, mut gid) = (0, 0);
    let fd = s.as_raw_fd();
    let mut hash = [0u8; 20];
    // SAFETY: kernel writes pid, credentials and CS_OPS_CDHASH into sized buffers.
    if !identity(s).is_some_and(|id| EDITORS.lock().is_ok_and(|known| known.contains(&id)))
        || !super::sticker_reply::from_editor(s, path)
        || unsafe {
            libc::getpeereid(fd, &mut uid, &mut gid) != 0
                || uid != libc::geteuid()
                || libc::getsockopt(
                    fd,
                    libc::SOL_LOCAL,
                    libc::LOCAL_PEERPID,
                    (&mut pid as *mut i32).cast(),
                    &mut len,
                ) != 0
                || pid <= 0
                || csops(pid, 5, hash.as_mut_ptr(), hash.len()) != 0
        }
    {
        return false;
    }
    let run = |args: &[&str]| {
        Command::new("/usr/bin/codesign")
            .args(args)
            .arg(path)
            .output()
            .ok()
            .filter(|o| o.status.success())
    };
    if run(&["--verify", "--strict"]).is_none() {
        return false;
    }
    let expected = format!(
        "CDHash={}",
        hash.iter().map(|b| format!("{b:02x}")).collect::<String>()
    );
    ["arm64", "x86_64"].iter().any(|arch| {
        run(&["-d", "--verbose=4", "--arch", arch]).is_some_and(|o| {
            String::from_utf8_lossy(&o.stderr)
                .lines()
                .any(|l| l == expected)
        })
    })
}

fn endpoint(list: &[u8], port: u16) -> bool {
    let target = format!("n127.0.0.1:8791->127.0.0.1:{port}");
    list.split(|b| *b == b'\n')
        .any(|line| line == target.as_bytes())
}

fn bridge() -> Result<TcpStream> {
    let pid = OWNED.load(Ordering::Acquire);
    if pid == 0 {
        return Err(OFF);
    }
    let tcp = TcpStream::connect_timeout(&([127, 0, 0, 1], 8791).into(), Duration::from_secs(2))
        .map_err(|_| OFF)?;
    let port = tcp.local_addr().map_err(|_| OFF)?.port();
    // Verify this accepted connection, not just a listener that could have changed.
    for _ in 0..3 {
        let output = Command::new("/usr/sbin/lsof")
            .args(["-nP", "-a", "-p", &pid.to_string(), "-iTCP", "-Fn"])
            .output()
            .map_err(|_| OFF)?;
        if OWNED.load(Ordering::Acquire) != pid {
            return Err(OFF);
        }
        if output.status.success() && endpoint(&output.stdout, port) {
            tcp.set_read_timeout(Some(Duration::from_secs(5)))
                .map_err(|_| OFF)?;
            tcp.set_write_timeout(Some(Duration::from_secs(3)))
                .map_err(|_| OFF)?;
            return Ok(tcp);
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    Err(OFF)
}

fn ticket(input: impl Read) -> Result<String> {
    let mut reader = BufReader::new(input.take(8192));
    let mut lines = (&mut reader).lines();
    if !lines
        .next()
        .and_then(|r| r.ok())
        .is_some_and(|v| v.starts_with("HTTP/1.1 200 "))
    {
        return Err(OFF);
    }
    let mut size = None;
    for line in lines {
        let line = line.map_err(|_| OFF)?;
        if line.is_empty() {
            break;
        }
        let (name, v) = line.split_once(':').ok_or(OFF)?;
        if name.eq_ignore_ascii_case("Content-Length") {
            size = v.trim().parse::<usize>().ok()
        }
    }
    let mut bytes = vec![0; size.filter(|n| *n <= 4096).ok_or(OFF)?];
    reader.read_exact(&mut bytes).map_err(|_| OFF)?;
    let v: Value = serde_json::from_slice(&bytes).map_err(|_| OFF)?;
    let key = v["ticket"].as_str().ok_or(OFF)?;
    if v["finish"] != true
        || key.len() != 43
        || !key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
    {
        return Err(OFF);
    }
    Ok(key.into())
}

fn relay(stream: &mut UnixStream) -> Result<String> {
    let mut tcp = bridge()?;
    tcp.write_all(b"POST /voice/session HTTP/1.1\r\nHost: 127.0.0.1:8791\r\nOrigin: http://127.0.0.1:8791\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}").map_err(|_|OFF)?;
    let key = ticket(&tcp)?;
    let mut req = "ws://127.0.0.1:8791/voice/ws"
        .into_client_request()
        .map_err(|_| OFF)?;
    req.headers_mut()
        .insert("Origin", "http://127.0.0.1:8791".parse().unwrap());
    let config = WebSocketConfig::default()
        .max_message_size(Some(65536))
        .max_frame_size(Some(65536));
    let (mut ws, _) =
        tungstenite::client::client_with_config(req, tcp, Some(config)).map_err(|_| OFF)?;
    ws.send(Message::Text(key.into())).map_err(|_| OFF)?;
    ws.get_mut()
        .set_read_timeout(Some(Duration::from_millis(8)))
        .map_err(|_| OFF)?;
    stream.set_nonblocking(true).map_err(|_| OFF)?;
    let mut deadline = Instant::now() + Duration::from_secs(45);
    let (mut ready, mut finishing) = (false, false);
    let mut frame = [0u8; 641];
    let mut used = 0;
    let mut draft = String::new();
    while Instant::now() < deadline {
        match stream.read(&mut frame[used..]) {
            Ok(0) => return Err(OFF),
            Ok(n) if ready && !finishing => {
                used += n;
                if used == 641 {
                    used = 0;
                    match frame[0] {
                        0 | 1 => ws
                            .send(Message::Binary(frame.to_vec().into()))
                            .map_err(|_| OFF)?,
                        2 if frame[1..].iter().all(|b| *b == 0) => {
                            finishing = true;
                            deadline = Instant::now() + Duration::from_secs(20);
                            ws.send(Message::Text("finish".into())).map_err(|_| OFF)?;
                        }
                        _ => return Err(OFF),
                    }
                }
            }
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
            _ => return Err(OFF),
        }
        let event = match ws.read() {
            Ok(Message::Text(s)) => serde_json::from_str::<Value>(&s).map_err(|_| OFF)?,
            Ok(Message::Ping(_) | Message::Pong(_)) => continue,
            Err(tungstenite::Error::Io(e))
                if matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) =>
            {
                continue
            }
            _ => return Err(OFF),
        };
        if event.get("install").is_some() {
            return Err("Set up recognition in Cockpit.");
        }
        if let Some(error) = event["error"].as_str() {
            return Err(if error.contains("in use") {
                "Voice in use in another window."
            } else {
                OFF
            });
        }
        if event["too_long"] == true {
            return Err("Speech too long. Try shorter phrases.");
        }
        if !ready && event.get("ready").is_some() {
            stream.write_all(b"R").map_err(|_| OFF)?;
            ready = true;
            deadline = Instant::now() + Duration::from_secs(300);
        }
        if ready && event["generation"] == 0 {
            if let Some(text) = event["text"].as_str() {
                draft.push_str(text);
                if draft.len() > 32768 {
                    return Err("Reply too long. Draft kept.");
                }
            }
            if finishing && event["finished"] == true {
                return if draft.trim().is_empty() {
                    Err("No speech detected. Try again.")
                } else {
                    Ok(draft.trim().into())
                };
            }
        }
    }
    Err(TIME)
}

pub(super) fn start(app: &AppHandle, dir: &Path, editor: PathBuf) -> io::Result<()> {
    let path = super::sticker_link::socket_path(dir, "voice")?;
    let listener = UnixListener::bind(&path)?;
    let handle = app.clone();
    std::thread::Builder::new()
        .name("sticker-voice".into())
        .spawn(move || {
            for mut stream in listener.incoming().flatten() {
                if !editor_peer(&stream, &editor)
                    || !handle
                        .get_webview_window("main")
                        .and_then(|w| w.url().ok())
                        .is_some_and(|url| url.as_str() == super::BACKEND_URL)
                {
                    continue;
                }
                let _ = std::thread::Builder::new().spawn(move || {
                    let reply = match relay(&mut stream) {
                        Ok(text) => json!({"text":text}),
                        Err(e) => json!({"error":e}),
                    };
                    let _ = stream.set_nonblocking(false);
                    let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));
                    let _ = writeln!(stream, "{reply}");
                });
            }
        })?;
    struct VoiceSocket {
        _path: super::sticker_link::SocketPath,
    }
    app.manage(VoiceSocket {
        _path: super::sticker_link::SocketPath(path),
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_connected_pair() {
        let list = b"p42\nn127.0.0.1:8791->127.0.0.1:45678\n";
        assert!(endpoint(list, 45678));
        assert!(!endpoint(list, 4567));
    }
    #[test]
    fn require_finish_and_reject_redirects() {
        for (status, finish, ok) in [(200, true, true), (302, true, false), (200, false, false)] {
            let body = json!({"ticket":"a".repeat(43),"finish":finish}).to_string();
            let response = format!(
                "HTTP/1.1 {status} Test\r\nContent-Length: {}\r\n\r\n{body}",
                body.len()
            );
            assert_eq!(ticket(response.as_bytes()).is_ok(), ok);
        }
    }
}
