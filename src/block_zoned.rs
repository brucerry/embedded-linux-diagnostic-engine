//! Read-only Linux zoned block queue labels; no zone enumeration or commands.
use crate::{
    block_stats::{identify, valid},
    sysfs::{attribute_status, open_attribute},
};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

type Reading<T> = Result<T, &'static str>;

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct ZonedLabels {
    pub(crate) model: Reading<&'static str>,
    pub(crate) zones: Reading<u64>,
    pub(crate) max_open: Reading<u64>,
    pub(crate) max_active: Reading<u64>,
}

fn bounded(path: &Path) -> Reading<String> {
    let mut buf = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(22)
        .read_to_string(&mut buf)
        .map_err(attribute_status)?;
    Ok(buf)
}

fn model(label: &str) -> Reading<&'static str> {
    match label.strip_suffix('\n').unwrap_or(label) {
        "none" => Ok("none"),
        "host-aware" => Ok("host_aware"),
        "host-managed" => Ok("host_managed"),
        _ => Err("invalid"),
    }
}

fn decimal(label: &str) -> Reading<u64> {
    let raw = label.strip_suffix('\n').unwrap_or(label);
    if raw.is_empty() || raw.len() > 20 || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err("invalid");
    }
    raw.parse().map_err(|_| "invalid")
}

pub(crate) fn sample(sys: &Path, disk: &str) -> Reading<ZonedLabels> {
    if !valid(disk) {
        return Err("invalid");
    }
    let identity = identify(sys, disk)?;
    let queue = identity.0.join("queue");
    let queue_id = || {
        let q = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        q.is_dir().then_some((q.dev(), q.ino())).ok_or("invalid")
    };
    let before = queue_id()?;
    let labels = ZonedLabels {
        model: bounded(&queue.join("zoned")).and_then(|s| model(&s)),
        zones: bounded(&queue.join("nr_zones")).and_then(|s| decimal(&s)),
        max_open: bounded(&queue.join("max_open_zones")).and_then(|s| decimal(&s)),
        max_active: bounded(&queue.join("max_active_zones")).and_then(|s| decimal(&s)),
    };
    if identify(sys, disk) != Ok(identity) || queue_id() != Ok(before) {
        return Err("changed");
    }
    Ok(labels)
}

fn observation(value: Reading<impl std::fmt::Display>) -> String {
    match value {
        Ok(v) => format!(r#"{{"status":"observed","value":"{v}"}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

pub(crate) fn run(disk: &str) -> Result<(), String> {
    if !valid(disk) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample(Path::new("/sys"), disk) {
        Ok(labels) => {
            let model = observation(labels.model);
            let zones = observation(labels.zones);
            let max_open = observation(labels.max_open);
            let max_active = observation(labels.max_active);
            format!(
                r#"{{"status":"observed","model":{model},"nr_zones":{zones},"max_open_zones":{max_open},"max_active_zones":{max_active}}}"#
            )
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_zoned","scope":"kernel_queue_labels_only","device":"{disk}","sample_relation":"separate_reads","device_opened":false,"zone_command_issued":false,"state_change":"none","result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn model_and_count_do_not_invent_support() {
        for (s, expected) in [
            ("host-managed\n", "host_managed"),
            ("host-aware", "host_aware"),
            ("none\n", "none"),
        ] {
            assert_eq!(model(s), Ok(expected));
        }
        for s in ["", "host-managed\n\n", "drive-managed", " none", "none\r\n"] {
            assert_eq!(model(s), Err("invalid"));
        }
        assert_eq!(decimal("0\n"), Ok(0));
        assert_eq!(decimal("18446744073709551615\n"), Ok(u64::MAX));
        for s in ["", "-1", "18446744073709551616", "1 2", "1\n\n"] {
            assert_eq!(decimal(s), Err("invalid"));
        }
    }

    #[test]
    fn observed_absence_is_not_missing_evidence() {
        let sys = std::env::temp_dir().join(format!("eld-zoned-label-{}", std::process::id()));
        let queue = sys.join("devices/virtual/block/test0/queue");
        fs::create_dir_all(&queue).unwrap();
        fs::create_dir(sys.join("block")).unwrap();
        symlink("../devices/virtual/block/test0", sys.join("block/test0")).unwrap();
        fs::write(queue.join("zoned"), "host-managed\n").unwrap();
        fs::write(queue.join("nr_zones"), "16384\n").unwrap();
        fs::write(queue.join("max_open_zones"), "0\n").unwrap();
        assert_eq!(
            sample(&sys, "test0"),
            Ok(ZonedLabels {
                model: Ok("host_managed"),
                zones: Ok(16384),
                max_open: Ok(0),
                max_active: Err("unavailable")
            })
        );
        fs::write(queue.join("zoned"), "none\n").unwrap();
        fs::write(queue.join("nr_zones"), "0\n").unwrap();
        symlink(queue.join("nr_zones"), queue.join("max_active_zones")).unwrap();
        assert_eq!(
            sample(&sys, "test0"),
            Ok(ZonedLabels {
                model: Ok("none"),
                zones: Ok(0),
                max_open: Ok(0),
                max_active: Err("invalid")
            })
        );
        symlink("../devices/virtual/block/test0", sys.join("block/test1")).unwrap();
        assert_eq!(sample(&sys, "missing0"), Err("unavailable"));
        assert_eq!(sample(&sys, "test1"), Err("invalid"));
        assert_eq!(sample(&sys, "../test0"), Err("invalid"));
        fs::remove_dir_all(sys).unwrap();
    }
}
