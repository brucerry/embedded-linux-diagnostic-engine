//! One kernel-maintained block-layer counter snapshot, with no block-device open.
use crate::sysfs::{attribute_status, bounded_text, open_attribute};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

pub(crate) fn valid(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 32
        && name.as_bytes()[0].is_ascii_alphanumeric()
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
}

pub(crate) fn parse(raw: &str) -> Option<Vec<u64>> {
    if raw.contains('\n') {
        return None;
    }
    let counters = raw
        .split_ascii_whitespace()
        .map(|text| {
            (text.len() <= 20 && text.bytes().all(|b| b.is_ascii_digit()))
                .then(|| text.parse().ok())
                .flatten()
        })
        .collect::<Option<Vec<_>>>()?;
    matches!(counters.len(), 11 | 15 | 17).then_some(counters)
}

pub(crate) fn read_stats(path: &Path) -> Result<String, &'static str> {
    let mut value = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(513)
        .read_to_string(&mut value)
        .map_err(attribute_status)?;
    if value.len() > 512 {
        return Err("invalid");
    }
    Ok(value.trim().to_owned())
}

pub(crate) fn identify(
    sys: &Path,
    name: &str,
) -> Result<(std::path::PathBuf, u64, u64), &'static str> {
    let entry = sys.join("block").join(name);
    let path = entry.canonicalize().map_err(attribute_status)?;
    if !path.starts_with(sys.join("devices")) || path.file_name() != Some(name.as_ref()) {
        return Err("invalid");
    }
    let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
    if !meta.is_dir() {
        return Err("invalid");
    }
    Ok((path, meta.dev(), meta.ino()))
}

pub(crate) const FIELDS: [&str; 17] = [
    "reads_completed",
    "reads_merged",
    "read_sectors_512",
    "read_ms",
    "writes_completed",
    "writes_merged",
    "written_sectors_512",
    "write_ms",
    "in_flight",
    "io_active_ms",
    "weighted_io_ms",
    "discards_completed",
    "discards_merged",
    "discarded_sectors_512",
    "discard_ms",
    "flushes_completed",
    "flush_ms",
];
fn observe(sys: &Path, name: &str) -> Result<String, String> {
    if !valid(name) {
        return Err("expected one kernel block-device name such as nvme0n1".into());
    }
    let identify = || identify(sys, name);
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"block_io_counters","device":"{name}","scope":"block_layer_counters_only""#
    );
    let status = |state| format!(r#"{prefix},"status":"{state}"}}"#);
    let id = match identify() {
        Ok(id) => id,
        Err(state) => return Ok(status(state)),
    };
    let raw = read_stats(&id.0.join("stat"));
    if identify() != Ok(id) {
        return Ok(status("changed"));
    }
    let counters = match raw {
        Ok(raw) => match parse(&raw) {
            Some(counters) => counters,
            None => return Ok(status("invalid")),
        },
        Err(state) => return Ok(status(state)),
    };
    let entries = FIELDS
        .iter()
        .zip(counters.iter())
        .map(|(key, value)| format!(r#""{key}":"{value}""#))
        .collect::<Vec<_>>()
        .join(",");
    Ok(format!(
        r#"{prefix},"status":"observed","field_count":{},"counters":{{{entries}}},"throughput_measured":false}}"#,
        counters.len()
    ))
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    println!("{}", observe(Path::new("/sys"), name)?);
    Ok(())
}

fn limit_field(path: &Path, zero_unknown: bool) -> String {
    let state = match bounded_text(path) {
        Ok(raw) => match raw.parse::<u64>() {
            Ok(v) if raw == v.to_string() && v == 0 && zero_unknown => "unavailable",
            Ok(v) if raw == v.to_string() && v > 0 => {
                return format!(r#"{{"status":"observed","bytes":"{v}"}}"#);
            }
            _ => "invalid",
        },
        Err(state) => state,
    };
    format!(r#"{{"status":"{state}"}}"#)
}

fn queue_profile(sys: &Path, name: &str) -> Result<String, String> {
    if !valid(name) {
        return Err("expected one kernel block-device name such as nvme0n1".into());
    }
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"block_queue_profile","device":"{name}","scope":"selected_queue_attributes_only""#
    );
    let withheld = |state| format!(r#"{prefix},"status":"{state}"}}"#);
    let id = match identify(sys, name) {
        Ok(id) => id,
        Err(state) => return Ok(withheld(state)),
    };
    let queue = id.0.join("queue");
    let queue_identity = || {
        let q = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        q.is_dir().then_some((q.dev(), q.ino())).ok_or("invalid")
    };
    let qid = match queue_identity() {
        Ok(id) => id,
        Err(state) => return Ok(withheld(state)),
    };
    let size = |name: &str, zero_unknown| limit_field(&queue.join(name), zero_unknown);
    let logical = size("logical_block_size", false);
    let physical = size("physical_block_size", false);
    let minimum = size("minimum_io_size", true);
    let optimal = size("optimal_io_size", true);
    let rotational = match bounded_text(&queue.join("rotational")) {
        Ok(v) if v == "0" => r#"{"status":"observed","value":false}"#.to_string(),
        Ok(v) if v == "1" => r#"{"status":"observed","value":true}"#.to_string(),
        Ok(_) => r#"{"status":"invalid"}"#.to_string(),
        Err(state) => format!(r#"{{"status":"{state}"}}"#),
    };
    if identify(sys, name) != Ok(id) || queue_identity() != Ok(qid) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{prefix},"status":"observed","logical_block_size":{logical},"physical_block_size":{physical},"minimum_io_size":{minimum},"optimal_io_size":{optimal},"rotational":{rotational}}}"#
    ))
}

pub(crate) fn run_profile(name: &str) -> Result<(), String> {
    println!("{}", queue_profile(Path::new("/sys"), name)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn queue_profile_preserves_zero_as_unknown_and_separates_geometry() {
        let root = std::env::temp_dir().join(format!("eld-block-queue-{}", std::process::id()));
        let dev = root.join("devices/block/sda");
        fs::create_dir_all(root.join("block")).unwrap();
        let q = dev.join("queue");
        fs::create_dir_all(&q).unwrap();
        symlink(&dev, root.join("block/sda")).unwrap();
        for (key, value) in [
            ("logical_block_size", "512"),
            ("physical_block_size", "4096"),
            ("minimum_io_size", "4096"),
            ("optimal_io_size", "0"),
            ("rotational", "0"),
        ] {
            fs::write(q.join(key), value).unwrap();
        }
        let row = queue_profile(&root, "sda").unwrap();
        for expected in [
            r#""logical_block_size":{"status":"observed","bytes":"512"}"#,
            r#""physical_block_size":{"status":"observed","bytes":"4096"}"#,
            r#""optimal_io_size":{"status":"unavailable"}"#,
            r#""rotational":{"status":"observed","value":false}"#,
        ] {
            assert!(row.contains(expected));
        }
        assert!(queue_profile(&root, "sdb")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        assert!(queue_profile(&root, "/dev/sda").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn reported_layout_and_units_are_explicit() {
        let root = std::env::temp_dir().join(format!("eld-block-stat-{}", std::process::id()));
        let dir = root.join("devices/block/nvme0n1");
        fs::create_dir_all(root.join("block")).unwrap();
        fs::create_dir_all(&dir).unwrap();
        symlink(&dir, root.join("block/nvme0n1")).unwrap();
        let sample = "0 0 18446744073709551615 0 0 0 3 0 0 1 2";
        fs::write(dir.join("stat"), sample).unwrap();
        let result = observe(&root, "nvme0n1").unwrap();
        assert!(result.contains(r#""field_count":11"#));
        assert!(result.contains(r#""read_sectors_512":"18446744073709551615""#));
        assert!(!result.contains("flushes"));
        assert_eq!(parse(&format!("{sample} 0 0 0 0")).unwrap().len(), 15);
        assert_eq!(parse(&format!("{sample} 0 0 0 0 0 0")).unwrap().len(), 17);
        assert!(parse(&format!("{sample} 0")).is_none());
        let padded = format!("{}\n", " 18446744073709551615".repeat(17));
        fs::write(dir.join("stat"), padded).unwrap();
        assert!(observe(&root, "nvme0n1")
            .unwrap()
            .contains(r#""field_count":17"#));
        fs::write(dir.join("stat"), " ".repeat(513)).unwrap();
        assert!(observe(&root, "nvme0n1")
            .unwrap()
            .contains(r#""status":"invalid""#));
        assert!(parse(&format!("{sample}\n")).is_none());
        assert!(observe(&root, "missing")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        assert!(observe(&root, "../nvme0n1").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
