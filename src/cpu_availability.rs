//! Read Linux CPU availability masks, never hotplug or infer process affinity.
use crate::numa::local_cpu_list;
use std::path::Path;

fn mask(root: &Path, name: &str) -> String {
    match local_cpu_list(&root.join(name)) {
        Ok(cpus) => format!(r#"{{"status":"observed","cpus":{cpus:?}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path) -> String {
    format!(
        concat!(
            r#"{{"schema_version":1,"kind":"linux_cpu_availability","scope":"kernel_cpu_masks_only","#,
            r#""sample_relation":"separate_reads","online":{},"offline":{},"present":{},"possible":{},"#,
            r#""process_affinity":"not_assessed","state_change":"none"}}"#
        ),
        mask(root, "online"),
        mask(root, "offline"),
        mask(root, "present"),
        mask(root, "possible")
    )
}

pub(crate) fn run() {
    println!("{}", report(Path::new("/sys/devices/system/cpu")));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::symlink, time::SystemTime};

    #[test]
    fn reports_independent_masks_and_withholds_invalid_or_missing() {
        let root = std::env::temp_dir().join(format!(
            "eld-cpu-availability-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(SystemTime::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        fs::write(root.join("online"), "0-1,8\n").unwrap();
        fs::write(root.join("offline"), "2-7,9-11\n").unwrap();
        fs::write(root.join("present"), "0-8\n").unwrap();
        fs::write(root.join("possible"), "0-8\n").unwrap();
        let first = report(&root);
        assert!(first.contains(r#""online":{"status":"observed","cpus":[0, 1, 8]}"#));
        assert!(first
            .contains(r#""offline":{"status":"observed","cpus":[2, 3, 4, 5, 6, 7, 9, 10, 11]}"#));
        assert!(
            first.contains(r#""present":{"status":"observed","cpus":[0, 1, 2, 3, 4, 5, 6, 7, 8]}"#)
        );

        fs::write(root.join("offline"), "\n").unwrap();
        fs::write(root.join("online"), "0-1000000\n").unwrap();
        fs::remove_file(root.join("present")).unwrap();
        fs::remove_file(root.join("possible")).unwrap();
        symlink(root.join("offline"), root.join("possible")).unwrap();
        let withheld = report(&root);
        assert!(withheld.contains(r#""offline":{"status":"observed","cpus":[]}"#));
        assert!(withheld.contains(r#""online":{"status":"invalid"}"#));
        assert!(withheld.contains(r#""present":{"status":"unavailable"}"#));
        assert!(withheld.contains(r#""possible":{"status":"invalid"}"#));
        fs::remove_dir_all(root).unwrap();
    }
}
