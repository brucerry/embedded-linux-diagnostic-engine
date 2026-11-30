//! Read selected Linux IRQ affinity observations without changing routing.
use crate::{numa::local_cpu_list, sysfs::attribute_status};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

pub(crate) const MAX_IRQ: u64 = i32::MAX as u64;

fn identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let meta = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !meta.is_dir() {
        return Err("invalid");
    }
    Ok((meta.dev(), meta.ino()))
}

fn field(value: Result<Vec<u32>, &'static str>) -> String {
    match value {
        Ok(cpus) => format!(r#"{{"status":"observed","cpus":{cpus:?}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn observation(dir: &Path, read: impl Fn(&Path) -> Result<Vec<u32>, &'static str>) -> String {
    let before = match identity(dir) {
        Ok(id) => id,
        Err(status) => return format!(r#"{{"status":"{status}"}}"#),
    };
    let requested = read(&dir.join("smp_affinity_list"));
    let effective = read(&dir.join("effective_affinity_list"));
    if identity(dir).ok() != Some(before) {
        return r#"{"status":"irq_entry_changed"}"#.to_owned();
    }
    format!(
        r#"{{"status":"observed","requested":{},"effective":{}}}"#,
        field(requested),
        field(effective)
    )
}

pub(crate) fn run(irq: u64) {
    let dir = Path::new("/proc/irq").join(irq.to_string());
    let result = observation(&dir, local_cpu_list);
    println!(
        r#"{{"schema_version":1,"kind":"linux_irq_affinity","irq":{irq},"scope":"explicit_irq_only","sample_relation":"separate_reads","result":{result}}}"#
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{cell::Cell, time::SystemTime};

    #[test]
    fn retains_distinct_values_and_missing_without_substitution() {
        let dir = std::env::temp_dir().join(format!(
            "eld-irq-{}-{:?}",
            std::process::id(),
            SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&dir).unwrap();
        fs::write(dir.join("smp_affinity_list"), "0-2,6\n").unwrap();
        let report = observation(&dir, local_cpu_list);
        assert!(report.contains(r#""requested":{"status":"observed","cpus":[0, 1, 2, 6]}"#));
        assert!(report.contains(r#""effective":{"status":"unavailable"}"#));
        fs::write(dir.join("effective_affinity_list"), "7,7\n").unwrap();
        assert!(observation(&dir, local_cpu_list).contains(r#""effective":{"status":"invalid"}"#));
        fs::write(dir.join("effective_affinity_list"), "2\n").unwrap();
        assert!(observation(&dir, local_cpu_list)
            .contains(r#""effective":{"status":"observed","cpus":[2]}"#));

        let old = dir.with_extension("retained");
        let moved = Cell::new(false);
        let changed = observation(&dir, |path| {
            let v = local_cpu_list(path);
            if !moved.replace(true) {
                fs::rename(&dir, &old).unwrap();
                fs::create_dir(&dir).unwrap();
            }
            v
        });
        assert_eq!(changed, r#"{"status":"irq_entry_changed"}"#);
        fs::remove_dir(&dir).unwrap();
        fs::remove_dir_all(&old).unwrap();
        assert_eq!(
            observation(&dir, local_cpu_list),
            r#"{"status":"unavailable"}"#
        );
    }
}
