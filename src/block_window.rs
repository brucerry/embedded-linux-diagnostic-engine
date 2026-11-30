//! Continuity check for a deliberately selected block I/O counter sampling window.
use crate::{
    block_stats::{self, FIELDS},
    sysfs::bounded_text,
};
use std::time::{Duration, Instant};

pub(crate) const MAX_WAIT_MS: u64 = 2000;
use std::{
    fs,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

#[derive(Debug, PartialEq, Eq)]
struct Identity {
    boot: String,
    sequence: u64,
    parent: PathBuf,
    device: u64,
    inode: u64,
}

fn valid_boot(s: &str) -> bool {
    s.len() == 36
        && s.bytes().enumerate().all(|(i, c)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                c == b'-'
            } else {
                c.is_ascii_digit() || matches!(c, b'a'..=b'f')
            }
        })
}

fn identity(sys: &Path, boot: &Path, name: &str) -> Result<Identity, &'static str> {
    if !crate::block_stats::valid(name) {
        return Err("invalid_selector");
    }
    let first = bounded_text(boot).map_err(|_| "boot_identity_unavailable")?;
    if !valid_boot(&first) || first.bytes().all(|c| c == b'0' || c == b'-') {
        return Err("boot_identity_unavailable");
    }
    let (path, dev, ino) = crate::block_stats::identify(sys, name)?;
    let seq = bounded_text(&path.join("diskseq")).map_err(|_| "diskseq_unavailable")?;
    let sequence = seq
        .parse::<u64>()
        .ok()
        .filter(|n| *n > 0 && n.to_string() == seq)
        .ok_or("diskseq_unavailable")?;
    if bounded_text(boot).ok().as_deref() != Some(first.as_str())
        || fs::symlink_metadata(&path).ok().map(|m| (m.dev(), m.ino())) != Some((dev, ino))
        || crate::block_stats::identify(sys, name).ok().as_ref() != Some(&(path.clone(), dev, ino))
    {
        return Err("identity_changed");
    }
    Ok(Identity {
        boot: first,
        sequence,
        parent: path,
        device: dev,
        inode: ino,
    })
}

#[cfg(test)]
fn check_continuity(
    sys: &Path,
    boot: &Path,
    device: &str,
    window: impl FnOnce(),
) -> Result<(), &'static str> {
    let before = identity(sys, boot, device)?;
    window();
    let after = identity(sys, boot, device)?;
    if before != after {
        return Err("identity_changed");
    }
    Ok(())
}

fn snapshot(sys: &Path, boot: &Path, name: &str) -> Result<(Identity, Vec<u64>), &'static str> {
    let before = identity(sys, boot, name)?;
    let reading = block_stats::read_stats(&before.parent.join("stat"));
    if identity(sys, boot, name)? != before {
        return Err("identity_changed");
    }
    let sample = block_stats::parse(&reading?).ok_or("invalid_counter_layout")?;
    Ok((before, sample))
}

fn counter_changes(before: &[u64], after: &[u64]) -> String {
    FIELDS
        .iter()
        .enumerate()
        .filter_map(|(i, key)| {
            let value = match (before.get(i), after.get(i)) {
                (None, None) => return None,
                (Some(a), Some(b)) if *key == "in_flight" => {
                    format!(r#"{{"status":"gauge","before":"{a}","after":"{b}"}}"#)
                }
                (Some(a), Some(b)) => match b.checked_sub(*a) {
                    Some(delta) => format!(r#"{{"status":"observed","delta":"{delta}"}}"#),
                    None => r#"{"status":"decreased_or_reset"}"#.to_owned(),
                },
                _ => r#"{"status":"not_comparable","reason":"field_missing"}"#.to_owned(),
            };
            Some(format!(r#""{key}":{value}"#))
        })
        .collect::<Vec<_>>()
        .join(",")
}

fn sample(
    sys: &Path,
    boot: &Path,
    name: &str,
    wait: u64,
    interval: impl FnOnce(),
) -> Result<String, String> {
    if !block_stats::valid(name) || !(1..=MAX_WAIT_MS).contains(&wait) {
        return Err("expected a block-device name and sample-ms in 1..=2000".into());
    }
    let start = Instant::now();
    let first = snapshot(sys, boot, name);
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"block_io_window","device":"{name}","requested_wait_ms":{wait},"throughput_measured":false"#
    );
    let lost = |reason| format!(r#"{prefix},"status":"not_comparable","reason":"{reason}"}}"#);
    let (original, before) = match first {
        Ok(v) => v,
        Err(reason) => return Ok(lost(reason)),
    };
    interval();
    let elapsed = start.elapsed().as_millis();
    match snapshot(sys, boot, name) {
        Ok((last, after)) if last == original => {
            let changes = counter_changes(&before, &after);
            Ok(format!(
                r#"{prefix},"status":"observed","continuity":"same_boot_diskseq_and_sysfs_inode","sample_start_interval_ms":{elapsed},"counters":{{{changes}}}}}"#
            ))
        }
        Ok(_) => Ok(lost("identity_changed")),
        Err(reason) => Ok(lost(reason)),
    }
}

pub(crate) fn run(name: &str, wait: u64) -> Result<(), String> {
    let output = sample(
        Path::new("/sys"),
        Path::new("/proc/sys/kernel/random/boot_id"),
        name,
        wait,
        || std::thread::sleep(Duration::from_millis(wait)),
    )?;
    println!("{output}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;
    const BOOT: &str = "11111111-1111-4111-8111-111111111111";

    #[test]
    fn real_sysfs_shape_requires_diskseq_and_refuses_changed_attachment_and_boot() {
        let root = std::env::temp_dir().join(format!("eld-block-window-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let p = root.join("devices/mock");
        fs::create_dir_all(&p).unwrap();
        fs::create_dir(root.join("block")).unwrap();
        symlink(&p, root.join("block/mock")).unwrap();
        let boot = root.join("boot_id");
        let seq = p.join("diskseq");
        fs::write(&boot, BOOT).unwrap();
        assert_eq!(
            check_continuity(&root, &boot, "mock", || panic!("must not sample")),
            Err("diskseq_unavailable")
        );
        fs::write(&seq, "7").unwrap();
        assert!(check_continuity(&root, &boot, "mock", || {}).is_ok());
        assert_eq!(
            check_continuity(&root, &boot, "mock", || fs::write(&seq, "8").unwrap()),
            Err("identity_changed")
        );
        assert_eq!(
            check_continuity(&root, &boot, "mock", || fs::write(
                &boot,
                "22222222-1111-4111-8111-111111111111"
            )
            .unwrap()),
            Err("identity_changed")
        );
        assert_eq!(
            check_continuity(&root, &boot, "../mock", || {}),
            Err("invalid_selector")
        );
        fs::write(&seq, "9").unwrap();
        fs::write(p.join("dev"), "8:0").unwrap();
        let stats = p.join("stat");
        fs::write(&stats, "9007199254740992 0 5 0 0 0 0 0 3 5 0").unwrap();
        let result = sample(&root, &boot, "mock", 1, || {
            fs::write(&stats, "9007199254740993 0 3 0 0 0 0 0 0 5 0").unwrap()
        })
        .unwrap();
        assert!(result.contains(r#""reads_completed":{"status":"observed","delta":"1"}"#));
        assert!(result.contains(r#""read_sectors_512":{"status":"decreased_or_reset"}"#));
        assert!(result.contains(r#""in_flight":{"status":"gauge","before":"3","after":"0"}"#));
        let refused = sample(&root, &boot, "mock", 1, || fs::write(&seq, "10").unwrap()).unwrap();
        assert!(refused.contains(r#""reason":"identity_changed""#));
        assert!(!refused.contains("counters"));
        assert_eq!(fs::read_to_string(p.join("dev")).unwrap(), "8:0");
        fs::remove_dir_all(root).unwrap();
    }
}
