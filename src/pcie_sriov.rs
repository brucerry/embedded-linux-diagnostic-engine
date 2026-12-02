//! Passive SR-IOV counters for one selected PCI function, as reported by Linux.
use crate::pcie::bdf;
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn count(raw: &str) -> Result<u16, &'static str> {
    let value = raw.parse::<u16>().map_err(|_| "invalid")?;
    if raw == value.to_string() {
        Ok(value)
    } else {
        Err("invalid")
    }
}

fn report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let by_id = index.join(&id);
    let identity = || {
        let target = fs::canonicalize(&by_id).map_err(attribute_status)?;
        if !target.starts_with(devices)
            || target.file_name().and_then(|v| v.to_str()) != Some(id.as_str())
        {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&target).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((target, meta.dev(), meta.ino()))
    };
    let device = json_string(&id);
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"kind":"pcie_sriov","device":{device},"status":"{status}"}}"#
        )
    };
    let first = match identity() {
        Ok(v) => v,
        Err(status) => return Ok(withheld(status)),
    };
    let field = |name: &str| match bounded_text(&first.0.join(name)).and_then(|raw| count(&raw)) {
        Ok(value) => format!(r#"{{"status":"observed","value":{value}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    let limit = field("sriov_totalvfs");
    let enabled = field("sriov_numvfs");
    if identity().ok().as_ref() != Some(&first) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pcie_sriov","device":{device},"status":"observed","sample_relation":"separate_reads","kernel_vf_limit":{limit},"enabled_vfs":{enabled}}}"#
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
    fn reports_only_selected_function_and_preserves_zero_missing_and_malformed() {
        let root = std::env::temp_dir().join(format!("eld-pci-sriov-{}", std::process::id()));
        let devices = root.join("devices");
        let index = root.join("index");
        let id = "0000:01:00.0";
        let device = devices.join("pcie").join(id);
        fs::create_dir_all(&device).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&device, index.join(id)).unwrap();
        fs::write(device.join("sriov_totalvfs"), "16\n").unwrap();
        fs::write(device.join("sriov_numvfs"), "0\n").unwrap();
        let sample = || report(&index, &devices, id).unwrap();
        let measured = sample();
        assert!(measured.contains(r#""sample_relation":"separate_reads""#));
        assert!(measured.contains(r#""kernel_vf_limit":{"status":"observed","value":16}"#));
        assert!(measured.contains(r#""enabled_vfs":{"status":"observed","value":0}"#));
        fs::remove_file(device.join("sriov_totalvfs")).unwrap();
        fs::write(device.join("sriov_numvfs"), "65536\n").unwrap();
        let rejected = sample();
        assert!(rejected.contains(r#""kernel_vf_limit":{"status":"unavailable"}"#));
        assert!(rejected.contains(r#""enabled_vfs":{"status":"invalid"}"#));
        fs::remove_file(device.join("sriov_numvfs")).unwrap();
        symlink("/dev/null", device.join("sriov_numvfs")).unwrap();
        assert!(sample().contains(r#""enabled_vfs":{"status":"invalid"}"#));
        for raw in ["", " 1", "01", "-1", "+1", "1.0", "65536"] {
            assert_eq!(count(raw), Err("invalid"));
        }
        assert_eq!(count("65535"), Ok(65535));
        assert!(report(&index, &devices, "../01:00.0").is_err());
        assert!(report(&index, &devices, "0000:02:00.0")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        let outside = root.join("foreign/0000:03:00.0");
        fs::create_dir_all(&outside).unwrap();
        symlink(&outside, index.join("0000:03:00.0")).unwrap();
        assert!(report(&index, &devices, "0000:03:00.0")
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }
}
