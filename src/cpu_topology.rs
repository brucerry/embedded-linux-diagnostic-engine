//! Read bounded topology labels for a selected logical CPU.
use crate::{
    numa::local_cpu_list,
    sysfs::{attribute_status, bounded_text, name_digits},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

pub(crate) const MAX_CPU: u64 = 9_999_999;

fn identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let meta = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !meta.is_dir() {
        return Err("invalid");
    }
    Ok((meta.dev(), meta.ino()))
}

fn label(path: &Path) -> String {
    match bounded_text(path) {
        Ok(raw) if raw == "-1" => r#"{"status":"kernel_reports_unavailable"}"#.to_owned(),
        Ok(raw) if name_digits(&raw) => match raw.parse::<i32>() {
            Ok(value) => format!(r#"{{"status":"observed","value":{value}}}"#),
            Err(_) => r#"{"status":"invalid"}"#.to_owned(),
        },
        Ok(_) => r#"{"status":"invalid"}"#.to_owned(),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path, cpu: u64) -> Result<String, String> {
    if cpu > MAX_CPU {
        return Err("CPU index outside supported range".into());
    }
    let dir = root.join(format!("cpu{cpu}"));
    let topology = dir.join("topology");
    let current = || Ok::<_, &str>((identity(&dir)?, identity(&topology)?));
    let result = (|| {
        let before = current()?;
        let package = label(&topology.join("physical_package_id"));
        let die = label(&topology.join("die_id"));
        let core = label(&topology.join("core_id"));
        let threads = match local_cpu_list(&topology.join("thread_siblings_list")) {
            Ok(cpus) => format!(r#"{{"status":"observed","cpus":{cpus:?}}}"#),
            Err(status) => format!(r#"{{"status":"{status}"}}"#),
        };
        if current().ok() != Some(before) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","package_id":{package},"die_id":{die},"core_id":{core},"thread_siblings":{threads}}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_topology","scope":"kernel_labels_only","cpu":{cpu},"sample_relation":"separate_reads","physical_topology":"not_verified","state_change":"none","result":{result}}}"#
    ))
}

pub(crate) fn run(cpu: u64) -> Result<(), String> {
    println!("{}", report(Path::new("/sys/devices/system/cpu"), cpu)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn preserves_zero_sentinel_unavailable_and_selected_registration() {
        let root = std::env::temp_dir().join(format!("eld-cpu-topology-{}", std::process::id()));
        let p = root.join("cpu0/topology");
        fs::create_dir(&root).unwrap();
        fs::create_dir_all(&p).unwrap();
        fs::write(p.join("core_id"), "0\n").unwrap();
        fs::write(p.join("die_id"), "-1\n").unwrap();
        fs::write(p.join("thread_siblings_list"), "0,8\n").unwrap();
        symlink(root.join("cpu0"), root.join("cpu3")).unwrap();
        let data = report(&root, 0).unwrap();
        assert!(data.contains(r#""core_id":{"status":"observed","value":0}"#));
        assert!(data.contains(r#""die_id":{"status":"kernel_reports_unavailable"}"#));
        assert!(data.contains(r#""package_id":{"status":"unavailable"}"#));
        assert!(data.contains(r#""thread_siblings":{"status":"observed","cpus":[0, 8]}"#));
        fs::write(p.join("core_id"), "-2\n").unwrap();
        assert!(report(&root, 0)
            .unwrap()
            .contains(r#""core_id":{"status":"invalid"}"#));
        assert!(report(&root, 3)
            .unwrap()
            .contains(r#""result":{"status":"invalid"}"#));
        assert!(report(&root, 2)
            .unwrap()
            .contains(r#""result":{"status":"unavailable"}"#));
        assert!(report(&root, MAX_CPU + 1).is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
