//! Linux sysfs queue limits, without I/O or a block-device open.
use crate::{
    block_stats::{identify, valid},
    sysfs::{attribute_status, open_attribute},
};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

type Status<T> = Result<T, &'static str>;

const LABELS: [(&str, &str, &str, u64); 4] = [
    ("max_sectors_kb", "configured_request_limit", "bytes", 1024),
    (
        "max_hw_sectors_kb",
        "hardware_transfer_limit",
        "bytes",
        1024,
    ),
    ("max_segment_size", "max_segment_size", "bytes", 1),
    ("max_segments", "max_segments", "count", 1),
];

fn decimal(text: &[u8], multiplier: u64) -> Status<u64> {
    let input = text.strip_suffix(b"\n").unwrap_or(text);
    if input.is_empty() || input.len() > 20 || !input.iter().all(u8::is_ascii_digit) {
        return Err("invalid");
    }
    input
        .iter()
        .try_fold(0_u64, |n, b| {
            n.checked_mul(10)?.checked_add(u64::from(b - b'0'))
        })
        .and_then(|n| n.checked_mul(multiplier))
        .ok_or("invalid")
}

fn read_limit(path: &Path, multiplier: u64) -> Status<u64> {
    let mut raw = Vec::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(22)
        .read_to_end(&mut raw)
        .map_err(attribute_status)?;
    decimal(&raw, multiplier)
}

pub(crate) fn sample_labels<const N: usize>(
    root: &Path,
    name: &str,
    labels: [(&str, u64); N],
) -> Status<[Status<u64>; N]> {
    if !valid(name) {
        return Err("invalid");
    }
    let disk = identify(root, name)?;
    let queue = disk.0.join("queue");
    let queue_id = || {
        let meta = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        meta.is_dir()
            .then_some((meta.dev(), meta.ino()))
            .ok_or("invalid")
    };
    let before = queue_id()?;
    let data = labels.map(|(file, factor)| read_limit(&queue.join(file), factor));
    if identify(root, name) != Ok(disk) || queue_id() != Ok(before) {
        return Err("changed");
    }
    Ok(data)
}

fn sample(root: &Path, name: &str) -> Status<[Status<u64>; 4]> {
    sample_labels(
        root,
        name,
        LABELS.map(|(file, _, _, multiplier)| (file, multiplier)),
    )
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    if !valid(name) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample(Path::new("/sys"), name) {
        Ok(data) => {
            let labels = LABELS
                .iter()
                .zip(data)
                .map(|((_, label, unit, _), value)| {
                    let field = match value {
                        Ok(value) => {
                            format!(r#"{{"status":"observed","unit":"{unit}","value":"{value}"}}"#)
                        }
                        Err(status) => format!(r#"{{"status":"{status}"}}"#),
                    };
                    format!(r#""{label}":{field}"#)
                })
                .collect::<Vec<_>>()
                .join(",");
            format!(r#"{{"status":"observed",{labels}}}"#)
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_transfer_limits","scope":"kernel_queue_transfer_limits_only","device":"{name}","sample_relation":"separate_reads","device_opened":false,"throughput_measured":false,"state_change":"none","result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn label_units_and_strict_overflow() {
        assert_eq!(decimal(b"1024\n", 1024), Ok(1_048_576));
        assert_eq!(decimal(b"0\n", 1), Ok(0));
        assert_eq!(decimal(b"18446744073709551615", 1), Ok(u64::MAX));
        for value in [
            &b"18014398509481984"[..],
            b"18446744073709551616",
            b"-1",
            b"1\r\n",
            b"1\n2",
            b"\xff",
            b"",
        ] {
            assert_eq!(decimal(value, 1024), Err("invalid"));
        }
    }

    #[test]
    fn fixture_distinguishes_missing_symlink_zero_and_kib() {
        let root = std::env::temp_dir().join(format!("eld-transfer-limits-{}", std::process::id()));
        let queue = root.join("devices/virtual/block/test0/queue");
        fs::create_dir_all(&queue).unwrap();
        fs::create_dir(root.join("block")).unwrap();
        symlink("../devices/virtual/block/test0", root.join("block/test0")).unwrap();
        fs::write(queue.join("max_sectors_kb"), "1024\n").unwrap();
        fs::write(queue.join("max_segments"), "0\n").unwrap();
        symlink("max_sectors_kb", queue.join("max_segment_size")).unwrap();
        assert_eq!(
            sample(&root, "test0"),
            Ok([Ok(1_048_576), Err("unavailable"), Err("invalid"), Ok(0)])
        );
        assert_eq!(sample(&root, "../test0"), Err("invalid"));
        assert_eq!(sample(&root, "absent0"), Err("unavailable"));
        fs::remove_dir_all(root).unwrap();
    }
}
