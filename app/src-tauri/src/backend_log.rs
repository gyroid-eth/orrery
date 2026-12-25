use std::{
    fs::{self, File, OpenOptions},
    io,
    path::Path,
};

const MAX_LOG_BYTES: u64 = 5 * 1024 * 1024;

pub(super) fn open(path: &Path) -> io::Result<File> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }

    // Serialize rotation and opening the replacement across sidecar spawns.
    let lock = match rotation_lock(path) {
        Ok(lock) => {
            if let Err(error) = rotate(path) {
                eprintln!("Could not rotate the ORRERY backend log: {error}");
            }
            Some(lock)
        }
        Err(error) => {
            eprintln!("Could not lock the ORRERY backend log for rotation: {error}");
            None
        }
    };

    let log = OpenOptions::new().create(true).append(true).open(path);
    drop(lock);
    log
}

fn rotation_lock(path: &Path) -> io::Result<File> {
    let lock_path = path.with_extension("log.lock");
    require_regular_or_missing(&lock_path)?;
    let lock = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .open(lock_path)?;
    lock.lock()?;
    Ok(lock)
}

fn rotate(path: &Path) -> io::Result<()> {
    let current = match fs::symlink_metadata(path) {
        Ok(current) if current.is_file() => current,
        Ok(_) => return Ok(()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(()),
        Err(error) => return Err(error),
    };
    if current.len() <= MAX_LOG_BYTES {
        return Ok(());
    }

    let backup = path.with_extension("log.1");
    require_regular_or_missing(&backup)?;
    fs::rename(path, backup)
}

fn require_regular_or_missing(path: &Path) -> io::Result<()> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if metadata.is_file() => Ok(()),
        Ok(_) => Err(io::Error::new(
            io::ErrorKind::InvalidData,
            format!("{} is not a regular file", path.display()),
        )),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        io::{Read, Write},
        path::PathBuf,
        sync::{
            atomic::{AtomicUsize, Ordering},
            Barrier,
        },
        thread,
    };

    struct TestLog(PathBuf);

    impl TestLog {
        fn new() -> Self {
            static NEXT: AtomicUsize = AtomicUsize::new(0);
            let dir = std::env::temp_dir().join(format!(
                "orrery-backend-log-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed),
            ));
            fs::create_dir(&dir).unwrap();
            Self(dir)
        }

        fn path(&self) -> PathBuf {
            self.0.join("backend.log")
        }

        fn fill(&self, marker: u8, size: u64) {
            let mut file = File::create(self.path()).unwrap();
            file.write_all(&[marker]).unwrap();
            file.set_len(size).unwrap();
        }
    }

    impl Drop for TestLog {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn creates_a_log_and_appends_at_the_limit() {
        let fixture = TestLog::new();
        let path = fixture.path();
        open(&path).unwrap().write_all(b"first").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"first");

        fixture.fill(b'a', MAX_LOG_BYTES);
        open(&path).unwrap().write_all(b"b").unwrap();
        assert_eq!(fs::metadata(&path).unwrap().len(), MAX_LOG_BYTES + 1);
        assert!(!path.with_extension("log.1").exists());
    }

    #[test]
    fn keeps_only_the_previous_generation_on_rotation() {
        let fixture = TestLog::new();
        let path = fixture.path();
        let backup = path.with_extension("log.1");

        for marker in [b'a', b'b'] {
            fixture.fill(marker, MAX_LOG_BYTES + 1);
            open(&path).unwrap().write_all(b"new").unwrap();
            assert_eq!(fs::read(&path).unwrap(), b"new");
            assert_eq!(fs::metadata(&backup).unwrap().len(), MAX_LOG_BYTES + 1);
            let mut first = [0];
            File::open(&backup).unwrap().read_exact(&mut first).unwrap();
            assert_eq!(first, [marker]);
        }
        assert!(!path.with_extension("log.2").exists());
    }

    #[test]
    fn retains_the_current_log_if_the_backup_is_not_a_regular_file() {
        let fixture = TestLog::new();
        let path = fixture.path();
        fixture.fill(b'a', MAX_LOG_BYTES + 1);
        let backup = path.with_extension("log.1");
        fs::create_dir(&backup).unwrap();
        fs::write(backup.join("keep"), b"keep").unwrap();

        open(&path).unwrap().write_all(b"b").unwrap();
        assert_eq!(fs::metadata(&path).unwrap().len(), MAX_LOG_BYTES + 2);
        assert_eq!(fs::read(backup.join("keep")).unwrap(), b"keep");
    }

    #[test]
    fn a_running_backend_keeps_its_output_across_a_rotation() {
        let fixture = TestLog::new();
        let path = fixture.path();
        let mut running = open(&path).unwrap();
        running.write_all(b"before;").unwrap();
        running.write_all(&vec![b'x'; MAX_LOG_BYTES as usize]).unwrap();

        let mut replacement = open(&path).unwrap(); // rotates
        running.write_all(b"after").unwrap();
        replacement.write_all(b"new").unwrap();

        let old = fs::read(path.with_extension("log.1")).unwrap();
        assert!(old.starts_with(b"before;") && old.ends_with(b"after"));
        assert_eq!(old.len() as u64, MAX_LOG_BYTES + 12);
        assert_eq!(fs::read(&path).unwrap(), b"new");
    }

    #[test]
    fn simultaneous_opens_keep_the_rotated_log_and_both_writes() {
        let fixture = TestLog::new();
        let path = fixture.path();
        fixture.fill(b'a', MAX_LOG_BYTES + 1);
        let ready = Barrier::new(2);
        thread::scope(|scope| {
            scope.spawn(|| {
                ready.wait();
                open(&path).unwrap().write_all(b"b").unwrap();
            });
            ready.wait();
            open(&path).unwrap().write_all(b"c").unwrap();
        });

        let mut new = fs::read(&path).unwrap();
        new.sort_unstable();
        assert_eq!(new, b"bc");
        assert_eq!(
            fs::metadata(path.with_extension("log.1")).unwrap().len(),
            MAX_LOG_BYTES + 1,
        );
    }
}
