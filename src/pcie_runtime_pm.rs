//! Report kernel runtime-PM state and accounting for one selected PCI function.
use crate::pcie::bdf;
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn directory_identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let st = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !st.is_dir() {
        return Err("invalid");
    }
    Ok((st.dev(), st.ino()))
}

fn state(raw: &str) -> Result<String, &'static str> {
    match raw {
        "active" | "suspended" | "suspending" | "resuming" | "unsupported" | "error" => {
            Ok(json_string(raw))
        }
        _ => Err("invalid"),
    }
}

fn milliseconds(raw: &str) -> Result<String, &'static str> {
    let value = raw.parse::<u64>().map_err(|_| "invalid")?;
    if raw == value.to_string() {
        // Keep the whole kernel u64 value through JS/JSON readers.
        Ok(json_string(raw))
    } else {
        Err("invalid")
    }
}

fn report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let registration = index.join(&id);
    let try_identity = || {
        let target = fs::canonicalize(&registration).map_err(attribute_status)?;
        if !target.starts_with(devices)
            || target.file_name().and_then(|name| name.to_str()) != Some(id.as_str())
        {
            return Err("invalid");
        }
        let pci = directory_identity(&target)?;
        let power = directory_identity(&target.join("power"))?;
        Ok((target, pci, power))
    };
    let device = json_string(&id);
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"kind":"pcie_runtime_pm","device":{device},"status":"{status}"}}"#
        )
    };
    let identity = match try_identity() {
        Ok(value) => value,
        Err(status) => return Ok(withheld(status)),
    };
    let power = identity.0.join("power");
    let field = |name: &str, decode: fn(&str) -> Result<String, &'static str>| match bounded_text(
        &power.join(name),
    )
    .and_then(|raw| decode(&raw))
    {
        Ok(value) => format!(r#"{{"status":"observed","value":{value}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    let runtime = field("runtime_status", state);
    let active = field("runtime_active_time", milliseconds);
    let suspended = field("runtime_suspended_time", milliseconds);
    if try_identity().ok().as_ref() != Some(&identity) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pcie_runtime_pm","device":{device},"status":"observed","sample_relation":"separate_reads","counter_unit":"milliseconds","runtime_status":{runtime},"runtime_active_time":{active},"runtime_suspended_time":{suspended}}}"#
    ))
}

pub(crate) fn run(selected: &str) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            selected
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn runtime_pm_keeps_kernel_states_zero_and_missing_separate() {
        let root = std::env::temp_dir().join(format!("eld-pci-rpm-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        fs::write(power.join("runtime_status"), "suspending\n").unwrap();
        fs::write(power.join("runtime_active_time"), "0\n").unwrap();
        let snapshot = report(&index, &devices, id).unwrap();
        assert!(snapshot.contains(r#""runtime_status":{"status":"observed","value":"suspending"}"#));
        assert!(snapshot.contains(r#""runtime_active_time":{"status":"observed","value":"0"}"#));
        assert!(snapshot.contains(r#""runtime_suspended_time":{"status":"unavailable"}"#));
        fs::rename(&power, pci.join("indirect")).unwrap();
        symlink(pci.join("indirect"), &power).unwrap();
        let refused = report(&index, &devices, id).unwrap();
        assert!(refused.ends_with(r#""status":"invalid"}"#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn version_one_snapshots_cannot_prove_registration_continuity() {
        let root =
            std::env::temp_dir().join(format!("eld-pci-rpm-continuity-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        let write_sample = || {
            fs::write(power.join("runtime_status"), "active\n").unwrap();
            fs::write(power.join("runtime_active_time"), "5\n").unwrap();
            fs::write(power.join("runtime_suspended_time"), "0\n").unwrap();
        };
        write_sample();
        let first = report(&index, &devices, id).unwrap();
        let old_identity = (directory_identity(&pci), directory_identity(&power));
        // Retain the old registration so its inodes cannot be recycled.
        fs::rename(&pci, devices.join("former-registration")).unwrap();
        fs::create_dir_all(&power).unwrap();
        write_sample();
        assert_ne!(old_identity.0, directory_identity(&pci));
        assert_ne!(old_identity.1, directory_identity(&power));
        assert_eq!(first, report(&index, &devices, id).unwrap());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn runtime_pm_rejects_unexpected_text_and_preserves_u64() {
        assert!(state("runtime unknown").is_err());
        assert_eq!(state("unsupported").unwrap(), r#""unsupported""#);
        for value in ["+1", "000", "-1", "18446744073709551616"] {
            assert!(milliseconds(value).is_err());
        }
        assert_eq!(
            milliseconds("18446744073709551615").unwrap(),
            r#""18446744073709551615""#
        );
    }
}
