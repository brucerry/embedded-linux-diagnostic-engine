//! One kernel-maintained block-layer counter snapshot, with no block-device open.
use crate::sysfs::{attribute_status, open_attribute};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

fn valid(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 32
        && name.as_bytes()[0].is_ascii_alphanumeric()
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
}

fn parse(raw: &str) -> Option<Vec<u64>> {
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

fn read_stats(path: &Path) -> Result<String, &'static str> {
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

fn observe(sys: &Path, name: &str) -> Result<String, String> {
    if !valid(name) {
        return Err("expected one kernel block-device name such as nvme0n1".into());
    }
    let entry = sys.join("block").join(name);
    let identify = || {
        let path = entry.canonicalize().map_err(attribute_status)?;
        if !path.starts_with(sys.join("devices")) || path.file_name() != Some(name.as_ref()) {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((path, meta.dev(), meta.ino()))
    };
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
    let keys = [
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
    let entries = keys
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

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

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
