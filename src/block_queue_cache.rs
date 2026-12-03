//! Read-only parser prototype for Linux queue/write_cache and queue/fua labels.
//! These labels do not prove data durability, flush handling, or physical device state.
type Status<T> = Result<T, &'static str>;

fn cache(raw: &str) -> Status<&'static str> {
    if raw.len() > 64 {
        return Err("invalid");
    }
    match raw.trim_end_matches('\n') {
        "write back" => Ok("write_back"),
        "write through" => Ok("write_through"),
        _ => Err("invalid"),
    }
}

fn fua(raw: &str) -> Status<bool> {
    match raw {
        "1" | "1\n" => Ok(true),
        "0" | "0\n" => Ok(false),
        _ => Err("invalid"),
    }
}

use crate::{
    block_stats::{identify, valid},
    sysfs::{attribute_status, open_attribute},
};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

fn bounded(path: &Path) -> Status<String> {
    let mut text = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(65)
        .read_to_string(&mut text)
        .map_err(attribute_status)?;
    (text.len() <= 64).then_some(text).ok_or("invalid")
}

fn sample(root: &Path, name: &str) -> Result<(Status<&'static str>, Status<bool>), &'static str> {
    if !valid(name) {
        return Err("invalid");
    }
    let id = identify(root, name)?;
    let queue = id.0.join("queue");
    let queue_id = || {
        let q = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        q.is_dir().then_some((q.dev(), q.ino())).ok_or("invalid")
    };
    let before = queue_id()?;
    let policy = bounded(&queue.join("write_cache")).and_then(|text| cache(&text));
    let force = bounded(&queue.join("fua")).and_then(|text| fua(&text));
    if identify(root, name) != Ok(id) || queue_id() != Ok(before) {
        return Err("changed");
    }
    Ok((policy, force))
}

fn observation<T>(reading: Status<T>, render: impl FnOnce(T) -> String) -> String {
    match reading {
        Ok(value) => format!(r#"{{"status":"observed","value":{}}}"#, render(value)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    if !valid(name) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample(Path::new("/sys"), name) {
        Ok((policy, fua)) => {
            let policy = observation(policy, |v| format!("\"{v}\""));
            let fua = observation(fua, |v| v.to_string());
            format!(r#"{{"status":"observed","write_cache":{policy},"fua":{fua}}}"#)
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_queue_cache","scope":"kernel_queue_labels_only","device":"{name}","sample_relation":"separate_reads","device_opened":false,"state_change":"none","durability_tested":false,"result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn policy_and_fua_are_independent_labels() {
        assert_eq!(cache("write back\n"), Ok("write_back"));
        assert_eq!(cache("write through\n"), Ok("write_through"));
        assert_eq!(fua("0\n"), Ok(false));
        assert_eq!(fua("1\n"), Ok(true));
    }
    #[test]
    fn rejects_malformed_whitespace_and_numbers() {
        for value in [
            "",
            "1",
            " write back",
            "write through\r\n",
            "write back\nwrite through",
        ] {
            assert_eq!(cache(value), Err("invalid"));
        }
        for value in ["", "01\n", "2\n", "0\n1\n"] {
            assert_eq!(fua(value), Err("invalid"));
        }
        assert_eq!(cache(&"x".repeat(65)), Err("invalid"));
    }
    #[test]
    fn reads_only_selected_queue_and_distinguishes_missing_false_and_symlink() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-queue-cache-{}", std::process::id()));
        let queue = root.join("devices/fake/disk0/queue");
        fs::create_dir_all(&queue).unwrap();
        fs::create_dir(root.join("block")).unwrap();
        symlink("../devices/fake/disk0", root.join("block/disk0")).unwrap();
        fs::write(queue.join("write_cache"), "write back\n").unwrap();
        assert_eq!(
            sample(&root, "disk0"),
            Ok((Ok("write_back"), Err("unavailable")))
        );
        fs::write(queue.join("fua"), "0\n").unwrap();
        assert_eq!(sample(&root, "disk0"), Ok((Ok("write_back"), Ok(false))));
        fs::remove_file(queue.join("fua")).unwrap();
        symlink(queue.join("write_cache"), queue.join("fua")).unwrap();
        assert_eq!(
            sample(&root, "disk0"),
            Ok((Ok("write_back"), Err("invalid")))
        );
        assert_eq!(sample(&root, "../disk0"), Err("invalid"));
        fs::remove_dir_all(root).unwrap();
    }
}
