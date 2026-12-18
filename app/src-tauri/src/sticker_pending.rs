//! One encrypted file per cockpit delivery. Window teardown never acknowledges it.
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

use serde_json::{json, Value};
use windows::Win32::Foundation::{LocalFree, HLOCAL};
use windows::Win32::Security::Cryptography::{
    CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
};

use crate::sticker_model::{validate_request, CloseOutcome, ShowRequest, StickerStore, MAX_REQUEST_BYTES};

// User-scope DPAPI also authenticates the ciphertext. No app key or bridge
// credential is written alongside it.
fn crypt(bytes: &[u8], protect: bool) -> io::Result<Vec<u8>> {
    let input = CRYPT_INTEGER_BLOB {
        cbData: bytes.len().try_into().map_err(|_| io::ErrorKind::InvalidData)?,
        pbData: bytes.as_ptr().cast_mut(),
    };
    let mut output = CRYPT_INTEGER_BLOB::default();
    // SAFETY: DPAPI reads input synchronously and allocates output on success.
    // Copy it before releasing the allocation with LocalFree.
    unsafe {
        if protect {
            CryptProtectData(&input, windows::core::PCWSTR::null(), None, None, None, CRYPTPROTECT_UI_FORBIDDEN, &mut output)
        } else {
            CryptUnprotectData(&input, None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, &mut output)
        }.map_err(|_| io::ErrorKind::InvalidData)?;
        if output.pbData.is_null() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let data = std::slice::from_raw_parts(output.pbData, output.cbData as usize).to_vec();
        let _ = LocalFree(Some(HLOCAL(output.pbData.cast())));
        Ok(data)
    }
}

fn path(dir: &Path, id: &str) -> io::Result<PathBuf> {
    // Cockpit generates one display-scoped identifier per single question.
    if id.len() != 33 || !id.starts_with('s') || !id[1..].bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    Ok(dir.join(format!("{id}.pending")))
}

pub fn save(dir: &Path, scope: &Value, request: &ShowRequest, original: Option<&Value>) -> io::Result<()> {
    let dest = path(dir, &request.request_id)?;
    let [item] = request.items.as_slice() else {
        return Err(io::ErrorKind::InvalidInput.into());
    };
    if item.id != request.request_id || item.file.is_some() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let mut question = item.to_json();
    if let Some(raw) = original {
        question["text"] = raw["text"].clone();
        question["detail"] = raw["detail"].clone();
    }
    // Whitelist display fields. In particular omit Demo identities, portrait,
    // drafts, reply attachments, socket generation, and delivery credentials.
    let record = json!({
        "scope": scope,
        "sync": request.sync.as_ref().map(Value::to_string),
        "requestId": request.request_id, "agent": request.agent,
        "provider": request.provider, "verifiedPeer": request.verified_peer,
        "replyReady": request.reply_ready, "replyRoute": request.reply_route,
        "items": [question]
    });
    validate_request(&record).map_err(|_| io::ErrorKind::InvalidData)?;
    write_record(dir, dest, &record)
}

fn write_record(dir: &Path, dest: PathBuf, record: &Value) -> io::Result<()> {
    let bytes = crypt(record.to_string().as_bytes(), true)?;
    fs::create_dir_all(dir)?;
    let temp = dest.with_extension("tmp");
    let mut file = File::create_new(&temp)?;
    let result = (|| {
        file.write_all(&bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&temp, dest)
    })();
    if result.is_err() {
        let _ = fs::remove_file(temp);
    }
    result
}

pub fn remove(dir: &Path, id: &str) -> io::Result<()> {
    // Legacy non-cockpit requests never had a backing file.
    let Ok(file) = path(dir, id) else { return Ok(()) };
    match fs::remove_file(file) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        result => result,
    }
}

// A storage failure must never turn an accepted reply into an unknown one.
pub fn finish(store: &mut StickerStore, label: &str, id: &str, dir: Option<&Path>) -> CloseOutcome {
    let outcome = store.close(label, Some(id));
    if let CloseOutcome::Finished { request_id, .. } | CloseOutcome::RequestClosed { request_id } = &outcome {
        if !dir.is_some_and(|dir| remove(dir, request_id).is_ok()) {
            eprintln!("Could not clear pending sticker");
        }
    }
    outcome
}

fn records(dir: &Path, scope: &Value) -> Vec<(PathBuf, Value)> {
    let Ok(entries) = fs::read_dir(dir) else { return Vec::new() };
    let mut files = entries.flatten().filter_map(|entry| {
        let file = entry.path();
        let id = file.file_stem()?.to_str()?;
        if path(dir, id).ok()? != file || !entry.file_type().ok()?.is_file() {
            return None;
        }
        Some((entry.metadata().ok()?.modified().ok()?, file))
    }).collect::<Vec<_>>();
    files.sort();
    files.into_iter().filter_map(|(_, file)| {
        let mut bytes = Vec::new();
        let limit = MAX_REQUEST_BYTES * 2;
        File::open(&file).ok()?.take(limit as u64 + 1).read_to_end(&mut bytes).ok()?;
        if bytes.len() > limit { return None; }
        let value: Value = serde_json::from_slice(&crypt(&bytes, false).ok()?).ok()?;
        if value.get("scope") != Some(scope) { return None; }
        Some((file, value))
    }).collect()
}

pub fn load(dir: &Path, scope: &Value) -> Vec<ShowRequest> {
    records(dir, scope).into_iter().filter_map(|(file, value)| {
        let mut request = validate_request(&value).ok()?;
        if path(dir, &request.request_id).ok()? != file { return None; }
        request.title = request.agent.clone().or_else(|| request.items[0].forwarded_from.clone());
        Some(request)
    }).collect()
}

fn receipt_id(operation: &str) -> String {
    format!("s{}", operation.replace('-', ""))
}

fn save_receipt(dir: &Path, scope: &Value, receipt: &Value) -> io::Result<()> {
    let dir = dir.join("receipts");
    let operation = receipt["operation_id"].as_str().ok_or(io::ErrorKind::InvalidInput)?;
    write_record(&dir, path(&dir, &receipt_id(operation))?, &json!({"scope":scope,"receipt":receipt}))
}

// A click can be retried. A delivered reply must never become sendable again.
pub fn finish_with_receipt(
    store: &mut StickerStore, label: &str, id: &str, dir: Option<&Path>,
    scope: Option<&Value>, receipt: &Value,
) -> Result<CloseOutcome, String> {
    let saved = dir.zip(scope).is_some_and(|(dir, scope)| save_receipt(dir, scope, receipt).is_ok());
    if !saved {
        if receipt["action"] != "reply" {
            return Err("Could not persist sticker dismissal".into());
        }
        eprintln!("Could not persist sticker reply receipt");
    }
    Ok(finish(store, label, id, dir))
}

pub fn load_receipts(dir: &Path, scope: &Value) -> Vec<Value> {
    let dir = dir.join("receipts");
    records(&dir, scope).into_iter().filter_map(|(file, value)| {
        let receipt = &value["receipt"];
        let id = receipt_id(receipt["operation_id"].as_str()?);
        if path(&dir, &id).ok()? != file { return None; }
        Some(receipt.clone())
    }).collect()
}

pub fn acknowledge(dir: &Path, operation: &str) -> io::Result<()> {
    remove(&dir.join("receipts"), &receipt_id(operation))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::windows::fs::OpenOptionsExt;
    use crate::sticker_model::{effective_demo_for_show, BeginShow, Monitor, Rect, StickerStore};

    #[test]
    fn a_connection_pin_is_not_a_persistent_route() {
        let request = validate_request(&json!({
            "agent":"Example", "replyRoute":r#"["Example","instance",3,5,"codex","%1","$1",5]:["epoch","bridge"]"#,
            "items":[{"id":"question","text":"Review?"}]
        })).unwrap();
        assert!(request.reply_route.is_none());
    }

    #[test]
    fn receipt_survives_a_lost_ack_without_restoring_the_card() {
        let operation = "abcdef01-2345-4678-9abc-def012345678";
        let dir = std::env::temp_dir().join(format!("sticker-receipt-{}", std::process::id()));
        let scope = json!(["fixture", 1234]);
        let receipt = json!({"action":"dismiss","operation_id":operation,"sync":json!({
            "key":{"origin_instance":"sample","request_id":"one","sender_id":i64::MAX},
            "revision":i64::MAX
        }).to_string()});
        save_receipt(&dir, &scope, &receipt).unwrap();
        assert!(load(&dir, &scope).is_empty());
        assert!(load_receipts(&dir, &json!(["other", 1234])).is_empty());
        assert_eq!(load_receipts(&dir, &scope), vec![receipt.clone()]);
        assert_eq!(load_receipts(&dir, &scope), vec![receipt]);
        acknowledge(&dir, operation).unwrap();
        assert!(load_receipts(&dir, &scope).is_empty());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn failed_dismiss_survives_disconnect_until_durable_retry() {
        let dir = std::env::temp_dir().join(format!("sticker-dismiss-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let id = format!("s{}", "a".repeat(32));
        let scope = json!(["fixture", 1234]);
        let sync = json!({"key":{"origin_instance":"sample","sender_id":7,"request_id":"one"},
                          "revision":1}).to_string();
        let card = validate_request(&json!({
            "requestId":id,"agent":"Example","sync":sync,"items":[{"id":id,"text":"Review?"}]
        })).unwrap();
        let mut receipt = json!({"operation_id":"abcdef01-2345-4678-9abc-def012345678",
                                 "action":"dismiss","sync":sync});
        let monitors = [Monitor {
            x:0., y:0., width:1200., height:900., scale:1., primary:true,
            work:Rect {x:0., y:0., width:1200., height:860.},
        }];
        let reconnect = || {
            let mut store = StickerStore::new();
            let mut cards = load(&dir, &scope);
            assert_eq!(cards.len(), 1);
            store.begin_show(cards.pop().unwrap(), "fixture".into(), &monitors).unwrap();
            let label = store.label_for_request(&id).unwrap().to_owned();
            (store, label)
        };
        save(&dir, &scope, &card, None).unwrap();
        // A regular file blocks receipt creation even for a privileged test user.
        fs::write(dir.join("receipts"), b"blocked").unwrap();
        for (root, binding) in [(None, Some(&scope)), (Some(dir.as_path()), None),
                                (Some(dir.as_path()), Some(&scope))] {
            let (mut store, label) = reconnect();
            assert!(finish_with_receipt(&mut store, &label, &id, root, binding, &receipt).is_err());
            assert!(store.session(&label).unwrap().item(&id).is_some());
            store.finish(&label);
            assert!(load_receipts(&dir, &scope).is_empty());
        }
        let (mut store, label) = reconnect();
        fs::remove_file(dir.join("receipts")).unwrap();
        finish_with_receipt(&mut store, &label, &id, Some(&dir), Some(&scope), &receipt).unwrap();
        assert!(load(&dir, &scope).is_empty());
        assert_eq!(load_receipts(&dir, &scope), vec![receipt.clone()]);

        // Once the terminal accepted a reply, failure must not enable another send.
        save(&dir, &scope, &card, None).unwrap();
        let (mut store, label) = reconnect();
        receipt["action"] = json!("reply");
        finish_with_receipt(&mut store, &label, &id, Some(&dir), None, &receipt).unwrap();
        assert!(store.session(&label).is_none());
        assert!(load(&dir, &scope).is_empty());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn restart_preserves_only_unanswered_questions() {
        let dir = std::env::temp_dir().join(format!("sticker-test-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let local = format!("s{}", "1".repeat(32));
        let peer = format!("s{}", "2".repeat(32));
        let route = r#"["Example","instance",3,5,"codex","%1","$1",5]"#;
        let request = validate_request(&json!({
            "requestId":local,"agent":"Example","replyRoute":route,
            "items":[{"id":local,"text":"Masked","eventID":"sticker:moment:v1",
                      "eventTime":"2026-01-01T00:00:00Z"}],
            "mask":true,"face":"omit","token":"omit"
        })).unwrap();
        let scope = json!(["distribution", "account", 1234]);
        save(&dir, &scope, &request, Some(&json!({"text":"Original question","detail":"Details"}))).unwrap();
        let data = fs::read(path(&dir, &local).unwrap()).unwrap();
        assert!(!String::from_utf8_lossy(&data).contains("Original question"));
        let plain = String::from_utf8(crypt(&data, false).unwrap()).unwrap();
        assert!(!plain.contains("omit") && !plain.contains("mask"));
        fs::write(dir.join(format!("s{}.pending", "3".repeat(32))), b"corrupt").unwrap();
        fs::write(dir.join(format!("s{}.pending", "4".repeat(32))), data).unwrap();
        fs::write(dir.join("unfinished.tmp"), b"partial").unwrap();
        let sync = json!({"key":{"origin_instance":"example","sender_id":i64::MAX,"request_id":"one"},
                          "revision":i64::MAX});
        let remote = validate_request(&json!({
            "sync":sync.to_string(),
            "requestId":peer,"agent":null,"verifiedPeer":true,"replyReady":false,
            "items":[{"id":peer,"text":"Peer question","forwardedFrom":"Example@lab"}]
        })).unwrap();
        save(&dir, &scope, &remote, None).unwrap();
        let restored = load(&dir, &scope).into_iter().find(|r| r.request_id == peer).unwrap();
        assert_eq!(restored.sync, Some(sync));
        assert!(restored.items[0].to_json().get("sync").is_none());
        for other in [json!(["other", "account", 1234]), json!(["distribution", "other", 1234]),
                      json!(["distribution", "account", 1235])] {
            assert!(load(&dir, &other).is_empty());
        }
        let monitors = [Monitor {
            x:0., y:0., width:1200., height:900., scale:1., primary:true,
            work:Rect {x:0., y:0., width:1200., height:860.},
        }];
        let restart = || {
            let mut store = StickerStore::new();
            let mask = json!({"active":true,"blocked":true});
            for mut request in load(&dir, &scope) {
                assert!(request.demo.is_none());
                request.demo = effective_demo_for_show(request.demo.as_ref(), Some(&mask));
                assert!(matches!(store.begin_show(request, "fixture".into(), &monitors).unwrap(),
                    BeginShow::Created { .. } | BeginShow::Appended { .. }));
            }
            store
        };
        let mut store = restart();
        let label = store.label_for_request(&local).unwrap().to_owned();
        let session = store.session(&label).unwrap();
        assert_eq!(session.window_title(), "ORRERY");
        assert_eq!(session.render_state()["demo"]["blocked"], true);
        assert_eq!(session.items.len(), 2);
        let key = session.local_id(&local, &local).unwrap();
        assert_eq!(session.item(&key).unwrap().text, "Original question");
        let other = session.local_id(&peer, &peer).unwrap();
        assert!(session.can_reply(&other).is_err());
        assert_eq!(session.destination(&other).unwrap().to_json(), json!({"peerSender":"Example@lab"}));
        store.finish(&label);
        assert_eq!(load(&dir, &scope).len(), 2);
        let mut store = restart();
        let other = store.session(&label).unwrap().local_id(&peer, &peer).unwrap();
        assert!(matches!(finish(&mut store, &label, &other, Some(&dir)), CloseOutcome::RequestClosed { .. }));
        let mut store = restart();
        assert!(store.label_for_request(&peer).is_none());
        let label = store.label_for_request(&local).unwrap();
        let attempt = store.begin_reply(&label, &local, "Yes").unwrap();
        assert_eq!(attempt.reply_route.as_deref(), Some(route));
        assert_eq!(attempt.question, "Original question");
        store.finish_reply(&label, &local, "changed");
        assert_eq!(load(&dir, &scope).len(), 1);
        let attempt = store.begin_reply(&label, &local, "Yes").unwrap();
        store.finish_reply(&label, &local, "unknown");
        // Late acceptance after the reply waiter is gone. Even a failed
        // deletion cannot keep the card in the live session.
        let held = File::options().read(true).share_mode(0).open(path(&dir, &local).unwrap()).unwrap();
        assert!(matches!(finish(&mut store, &label, &attempt.original_id, Some(&dir)), CloseOutcome::Finished { .. }));
        assert_eq!(store.sessions().count(), 0);
        drop(held);
        let mut store = restart();
        assert!(matches!(finish(&mut store, &label, &local, Some(&dir)), CloseOutcome::Finished { .. }));
        assert_eq!(finish(&mut store, &label, &local, Some(&dir)), CloseOutcome::UnknownWindow);
        assert_eq!(restart().sessions().count(), 0);
        fs::remove_dir_all(dir).unwrap();
    }
}
