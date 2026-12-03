//! Read-only Linux queue limit labels. This never opens a block device or
//! issues discard, TRIM, UNMAP, zeroing, or write requests.

use crate::{
    block_stats::{identify, valid},
    sysfs::{attribute_status, open_attribute},
};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

type Status<T> = Result<T, &'static str>;

#[derive(Debug, PartialEq, Eq)]
pub(crate) struct DiscardLabels {
    pub(crate) granularity_bytes: Status<u64>,
    pub(crate) hardware_limit_bytes: Status<u64>,
    pub(crate) configured_limit_bytes: Status<u64>,
}

fn decimal(raw: &str) -> Status<u64> {
    let input = raw.strip_suffix('\n').unwrap_or(raw);
    if input.is_empty() || input.len() > 20 || !input.bytes().all(|b| b.is_ascii_digit()) {
        return Err("invalid");
    }
    input.parse().map_err(|_| "invalid")
}

fn read_limit(path: &Path) -> Status<u64> {
    let mut text = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(22)
        .read_to_string(&mut text)
        .map_err(attribute_status)?;
    decimal(&text)
}

pub(crate) fn sample(root: &Path, name: &str) -> Status<DiscardLabels> {
    if !valid(name) {
        return Err("invalid");
    }
    let disk_id = identify(root, name)?;
    let queue = disk_id.0.join("queue");
    let queue_id = || {
        let meta = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        meta.is_dir()
            .then_some((meta.dev(), meta.ino()))
            .ok_or("invalid")
    };
    let before = queue_id()?;
    let labels = DiscardLabels {
        granularity_bytes: read_limit(&queue.join("discard_granularity")),
        hardware_limit_bytes: read_limit(&queue.join("discard_max_hw_bytes")),
        configured_limit_bytes: read_limit(&queue.join("discard_max_bytes")),
    };
    if identify(root, name) != Ok(disk_id) || queue_id() != Ok(before) {
        return Err("changed");
    }
    Ok(labels)
}

fn observation(reading: Status<u64>) -> String {
    match reading {
        // Exact decimal strings avoid lossy conversion of u64 in JS clients.
        Ok(v) => format!(r#"{{"status":"observed","value_bytes":"{v}"}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    if !valid(name) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample(Path::new("/sys"), name) {
        Ok(labels) => {
            let granularity = observation(labels.granularity_bytes);
            let hardware = observation(labels.hardware_limit_bytes);
            let configured = observation(labels.configured_limit_bytes);
            format!(
                r#"{{"status":"observed","granularity":{granularity},"hardware_limit":{hardware},"configured_limit":{configured}}}"#
            )
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_discard_limits","scope":"kernel_queue_limits_only","device":"{name}","sample_relation":"separate_reads","device_opened":false,"discard_issued":false,"state_change":"none","result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn numeric_labels_distinguish_zero_and_bounded_u64() {
        assert_eq!(decimal("0\n"), Ok(0));
        assert_eq!(decimal("4096"), Ok(4096));
        assert_eq!(decimal("18446744073709551615\n"), Ok(u64::MAX));
        for v in [
            "",
            "\n",
            "18446744073709551616\n",
            "-1\n",
            "1\n\n",
            " 1",
            "0\r\n",
            "1\n2",
            "０",
        ] {
            assert_eq!(decimal(v), Err("invalid"), "{v:?}");
        }
    }

    #[test]
    fn distinct_limits_and_fail_closed_attributes() {
        let root = std::env::temp_dir().join(format!("eld-discard-label-{}", std::process::id()));
        let queue = root.join("devices/virtual/block/test0/queue");
        fs::create_dir_all(&queue).unwrap();
        fs::create_dir(root.join("block")).unwrap();
        symlink("../devices/virtual/block/test0", root.join("block/test0")).unwrap();
        fs::write(queue.join("discard_granularity"), "4096\n").unwrap();
        fs::write(queue.join("discard_max_hw_bytes"), "65536\n").unwrap();
        fs::write(queue.join("discard_max_bytes"), "0\n").unwrap();
        assert_eq!(
            sample(&root, "test0"),
            Ok(DiscardLabels {
                granularity_bytes: Ok(4096),
                hardware_limit_bytes: Ok(65536),
                configured_limit_bytes: Ok(0)
            })
        );
        fs::remove_file(queue.join("discard_max_hw_bytes")).unwrap();
        fs::remove_file(queue.join("discard_max_bytes")).unwrap();
        symlink(
            queue.join("discard_granularity"),
            queue.join("discard_max_bytes"),
        )
        .unwrap();
        assert_eq!(
            sample(&root, "test0"),
            Ok(DiscardLabels {
                granularity_bytes: Ok(4096),
                hardware_limit_bytes: Err("unavailable"),
                configured_limit_bytes: Err("invalid")
            })
        );
        assert_eq!(sample(&root, "../test0"), Err("invalid"));
        assert_eq!(sample(&root, "test1"), Err("unavailable"));
        symlink("../devices/virtual/block/test0", root.join("block/test1")).unwrap();
        assert_eq!(sample(&root, "test1"), Err("invalid"));
        fs::remove_dir_all(root).unwrap();
    }
}
