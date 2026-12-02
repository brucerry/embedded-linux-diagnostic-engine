//! Read the kernel's description of one explicitly selected cache entry.
use crate::{
    cpu_topology::MAX_CPU,
    numa::local_cpu_list,
    sysfs::{attribute_status, bounded_text, name_digits, numeric_json},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

pub(crate) const MAX_INDEX: u64 = 4095;

fn identity(p: &Path) -> Result<(u64, u64), &'static str> {
    let m = fs::symlink_metadata(p).map_err(attribute_status)?;
    if !m.is_dir() {
        return Err("invalid");
    }
    Ok((m.dev(), m.ino()))
}

fn kib_to_bytes(text: &str) -> Result<u64, &'static str> {
    let digits = text.strip_suffix('K').ok_or("invalid")?;
    if !name_digits(digits) {
        return Err("invalid");
    }
    digits
        .parse::<u64>()
        .ok()
        .and_then(|v| v.checked_mul(1024))
        .ok_or("invalid")
}

fn render<T>(v: Result<T, &'static str>, value: impl FnOnce(T) -> String) -> String {
    match v {
        Ok(v) => format!(r#"{{"status":"observed",{} }}"#, value(v)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path, cpu: u64, index: u64) -> Result<String, String> {
    if cpu > MAX_CPU || index > MAX_INDEX {
        return Err("CPU or cache index outside supported range".into());
    }
    let cpu_dir = root.join(format!("cpu{cpu}"));
    let cache = cpu_dir.join("cache");
    let dir = cache.join(format!("index{index}"));
    let current = || Ok::<_, &str>((identity(&cpu_dir)?, identity(&cache)?, identity(&dir)?));
    let result = (|| {
        let before = current()?;
        let kind = render(
            bounded_text(&dir.join("type")).and_then(|s| match s.as_str() {
                "Data" | "Instruction" | "Unified" | "Separate" => Ok(s),
                _ => Err("invalid"),
            }),
            |s| format!(r#""value":"{s}""#),
        );
        let capacity = render(
            bounded_text(&dir.join("size")).and_then(|s| kib_to_bytes(&s)),
            |n| format!(r#""value":"{n}""#),
        );
        let sharing = render(local_cpu_list(&dir.join("shared_cpu_list")), |cpus| {
            format!(r#""cpus":{cpus:?}"#)
        });
        let level = numeric_json(&dir.join("level"), false);
        let line = numeric_json(&dir.join("coherency_line_size"), false);
        if current().ok() != Some(before) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","cache_type":{kind},"level":{level},"capacity_bytes":{capacity},"line_bytes":{line},"shared_cpus":{sharing}}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_cache","cpu":{cpu},"cache_index":{index},"scope":"kernel_cache_labels_only","sample_relation":"separate_reads","performance":"not_assessed","state_change":"none","result":{result}}}"#
    ))
}

pub(crate) fn run(cpu: u64, index: u64) -> Result<(), String> {
    println!(
        "{}",
        report(Path::new("/sys/devices/system/cpu"), cpu, index)?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn bounded_units_and_selected_entry() {
        assert_eq!(kib_to_bytes("32K"), Ok(32768));
        for bad in ["32", "-1K", "32 KiB", "1M", "18446744073709551615K"] {
            assert_eq!(kib_to_bytes(bad), Err("invalid"));
        }
        let root = std::env::temp_dir().join(format!("eld-cpu-cache-{}", std::process::id()));
        let p = root.join("cpu0/cache/index2");
        fs::create_dir(&root).unwrap();
        fs::create_dir_all(&p).unwrap();
        fs::write(p.join("size"), "32K\n").unwrap();
        fs::write(p.join("type"), "Data\n").unwrap();
        fs::write(p.join("shared_cpu_list"), "0,8\n").unwrap();
        symlink(&p, p.with_file_name("index3")).unwrap();
        let observed = report(&root, 0, 2).unwrap();
        assert!(observed.contains(r#""capacity_bytes":{"status":"observed","value":"32768""#));
        assert!(observed.contains(r#""shared_cpus":{"status":"observed","cpus":[0, 8]"#));
        assert!(observed.contains(r#""line_bytes":{"status":"unavailable"}"#));
        assert!(report(&root, 0, 3)
            .unwrap()
            .contains(r#""result":{"status":"invalid"}"#));
        assert!(report(&root, 0, 1)
            .unwrap()
            .contains(r#""result":{"status":"unavailable"}"#));
        assert!(report(&root, 0, MAX_INDEX + 1).is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
