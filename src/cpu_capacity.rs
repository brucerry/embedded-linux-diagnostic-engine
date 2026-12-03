//! Read the kernel's optional scheduler scale, not a CPU benchmark.
use crate::{
    cpu_topology::MAX_CPU,
    sysfs::{attribute_status, bounded_text, name_digits},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn identity(dir: &Path) -> Result<(u64, u64), &'static str> {
    let meta = fs::symlink_metadata(dir).map_err(attribute_status)?;
    if !meta.is_dir() {
        return Err("invalid");
    }
    Ok((meta.dev(), meta.ino()))
}

fn sample(root: &Path, cpu: u64) -> Result<u64, &'static str> {
    if cpu > MAX_CPU {
        return Err("invalid");
    }
    let dir = root.join(format!("cpu{cpu}"));
    let initial = identity(&dir)?;
    let reading = bounded_text(&dir.join("cpu_capacity"));
    if identity(&dir).ok() != Some(initial) {
        return Err("changed");
    }
    let raw = reading?;
    if !name_digits(&raw) {
        return Err("invalid");
    }
    raw.parse().map_err(|_| "invalid")
}

pub(crate) fn run(cpu: u64) {
    let value = match sample(Path::new("/sys/devices/system/cpu"), cpu) {
        Ok(scale) => format!(r#"{{"status":"observed","value":"{scale}"}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_cpu_capacity","cpu":{cpu},"scope":"kernel_scheduler_scale","performance_measured":false,"state_change":"none","result":{value}}}"#
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn preserves_observed_scale_and_receives_only_a_selected_regular_attribute() {
        let root = std::env::temp_dir().join(format!("eld-cpu-capacity-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let p = root.join("cpu0");
        fs::create_dir(&p).unwrap();
        let file = p.join("cpu_capacity");
        assert_eq!(sample(&root, 0), Err("unavailable"));
        assert_eq!(sample(&root, MAX_CPU + 1), Err("invalid"));
        for (text, expected) in [
            ("1024\n", Ok(1024)),
            ("512\n", Ok(512)),
            ("0\n", Ok(0)),
            ("-1\n", Err("invalid")),
            ("1 2\n", Err("invalid")),
            ("18446744073709551616\n", Err("invalid")),
        ] {
            fs::write(&file, text).unwrap();
            assert_eq!(sample(&root, 0), expected);
        }
        symlink(&p, root.join("cpu1")).unwrap();
        assert_eq!(sample(&root, 1), Err("invalid"));
        fs::remove_file(&file).unwrap();
        fs::create_dir(&file).unwrap();
        assert_eq!(sample(&root, 0), Err("invalid"));
        fs::remove_dir_all(root).unwrap();
    }
}
