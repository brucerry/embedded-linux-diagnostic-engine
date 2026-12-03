use std::fs;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

const MAX_ENTRIES: usize = 128;

fn interface_number(name: &str) -> Option<u32> {
    let n = name.strip_prefix("ipmi")?;
    if n.len() > 10 || !crate::sysfs::name_digits(n) || (n.len() > 1 && n.starts_with('0')) {
        return None;
    }
    n.parse::<i32>().ok().map(|n| n as u32)
}

fn scan(root: &Path) -> Result<Vec<u32>, &'static str> {
    use crate::sysfs::attribute_status;
    let before = fs::symlink_metadata(root).map_err(attribute_status)?;
    if !before.is_dir() {
        return Err("invalid");
    }
    let mut found = Vec::new();
    for (i, row) in fs::read_dir(root).map_err(attribute_status)?.enumerate() {
        if i >= MAX_ENTRIES {
            return Err("limit_exceeded");
        }
        let row = row.map_err(attribute_status)?;
        if let Some(n) = row.file_name().to_str().and_then(interface_number) {
            if !row.file_type().map_err(attribute_status)?.is_symlink() {
                return Err("invalid");
            }
            found.push(n);
        }
    }
    let after = fs::symlink_metadata(root).map_err(attribute_status)?;
    if !after.is_dir()
        || (after.dev(), after.ino(), after.mtime(), after.mtime_nsec())
            != (
                before.dev(),
                before.ino(),
                before.mtime(),
                before.mtime_nsec(),
            )
    {
        return Err("changed");
    }
    found.sort_unstable();
    Ok(found)
}

fn report(root: &Path) -> String {
    let (status, labels) = match scan(root) {
        Ok(numbers) => (
            "observed",
            format!(
                "[{}]",
                numbers
                    .iter()
                    .map(|n| format!(r#""ipmi{n}""#))
                    .collect::<Vec<_>>()
                    .join(",")
            ),
        ),
        Err(status) => (status, "null".to_owned()),
    };
    format!(
        r#"{{"schema_version":1,"kind":"ipmi_class_inventory","scope":"sysfs_class_registrations_only","status":"{status}","interface_labels":{labels},"bmc_health":"not_assessed","device_opened":false,"commands_sent":false}}"#
    )
}

pub(crate) fn run() {
    println!("{}", report(Path::new("/sys/class/ipmi")));
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn class_names_are_kernel_shaped() {
        assert_eq!(interface_number("ipmi0"), Some(0));
        assert_eq!(interface_number("ipmi2147483647"), Some(2147483647));
        for invalid in [
            "ipmi",
            "ipmi00",
            "ipmi2147483648",
            "ipmi-1",
            "ipmi1/x",
            "IPMI0",
        ] {
            assert_eq!(interface_number(invalid), None);
        }
    }

    #[test]
    fn observes_only_entry_metadata_and_refuses_nonclass_nodes() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-ipmi-{}-fixture", std::process::id()));
        fs::create_dir(&root).unwrap();
        let dir = root.join("class");
        assert_eq!(scan(&dir), Err("unavailable"));
        fs::create_dir(&dir).unwrap();
        assert_eq!(scan(&dir), Ok(vec![]));
        symlink("../absent-and-never-followed", dir.join("ipmi2")).unwrap();
        symlink("../absent-and-never-followed", dir.join("ipmi11")).unwrap();
        fs::write(dir.join("ipmi00"), b"ignored").unwrap();
        assert_eq!(scan(&dir), Ok(vec![2, 11]));
        fs::write(dir.join("ipmi1"), b"not a registration").unwrap();
        assert_eq!(scan(&dir), Err("invalid"));
        fs::remove_file(dir.join("ipmi1")).unwrap();
        for i in 0..MAX_ENTRIES {
            fs::write(dir.join(format!("non-ipmi-{i}")), b"").unwrap();
        }
        assert_eq!(scan(&dir), Err("limit_exceeded"));
        fs::remove_dir_all(root).unwrap();
    }
}
