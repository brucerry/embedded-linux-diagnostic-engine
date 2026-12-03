use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn valid_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && name.as_bytes()[0].is_ascii_alphanumeric()
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
}

fn read(path: &Path, decode: impl FnOnce(&str) -> Option<String>) -> String {
    match bounded_text(path).and_then(|v| decode(&v).ok_or("invalid")) {
        Ok(value) => format!(r#"{{"status":"observed","value":{value}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(class: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !valid_name(name) {
        return Err("expected one canonical Linux power supply name".to_owned());
    }
    let entry = class.join(name);
    let identify = || {
        let p = fs::canonicalize(&entry).map_err(attribute_status)?;
        if !p.starts_with(devices)
            || p.file_name().and_then(|s| s.to_str()) != Some(name)
            || p.parent()
                .and_then(Path::file_name)
                .and_then(|s| s.to_str())
                != Some("power_supply")
        {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&p).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((p, meta.dev(), meta.ino()))
    };
    let header = format!(
        r#"{{"schema_version":1,"kind":"linux_power_supply_presence","supply":{},"scope":"selected_sysfs_status_only","sample_relation":"separate_reads","state_change":"none""#,
        json_string(name)
    );
    let base = |status| format!(r#"{header},"status":"{status}"}}"#);
    let bound = match identify() {
        Ok(identity) => identity,
        Err(status) => return Ok(base(status)),
    };
    let supply_type = read(&bound.0.join("type"), |s| {
        (!s.is_empty()
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b" _-".contains(&b)))
        .then(|| json_string(s))
    });
    let online = read(&bound.0.join("online"), |s| match s {
        "0" | "1" | "2" => Some(s.to_owned()),
        _ => None,
    });
    let present = read(&bound.0.join("present"), |s| match s {
        "0" => Some("false".to_owned()),
        "1" => Some("true".to_owned()),
        _ => None,
    });
    if identify().ok().as_ref() != Some(&bound) {
        return Ok(base("changed"));
    }
    Ok(format!(
        r#"{header},"status":"supply_observed","type":{supply_type},"online_code":{online},"present":{present}}}"#
    ))
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/class/power_supply"),
            Path::new("/sys/devices"),
            name
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn type_online_and_present_remain_separate_and_bounded() {
        let root = std::env::temp_dir().join(format!("eld-power-supply-{}", std::process::id()));
        let class = root.join("class");
        let devices = root.join("devices");
        let supply = devices.join("virtual/power_supply/test-usb");
        fs::create_dir_all(&class).unwrap();
        fs::create_dir_all(&supply).unwrap();
        let run = || report(&class, &devices, "test-usb").unwrap();
        assert!(run().ends_with(r#""status":"unavailable"}"#));
        symlink(&supply, class.join("test-usb")).unwrap();
        fs::write(supply.join("type"), b"USB_PD_PPS\n").unwrap();
        fs::write(supply.join("online"), b"2\n").unwrap();
        fs::write(supply.join("present"), b"0\n").unwrap();
        let first = run();
        assert!(first.contains(r#""type":{"status":"observed","value":"USB_PD_PPS"}"#));
        assert!(first.contains(r#""online_code":{"status":"observed","value":2}"#));
        assert!(first.contains(r#""present":{"status":"observed","value":false}"#));
        fs::write(supply.join("online"), b"3\n").unwrap();
        fs::remove_file(supply.join("present")).unwrap();
        assert!(run()
            .contains(r#""online_code":{"status":"invalid"},"present":{"status":"unavailable"}"#));
        symlink(supply.join("type"), supply.join("present")).unwrap();
        assert!(run().contains(r#""present":{"status":"invalid"}"#));
        fs::remove_file(class.join("test-usb")).unwrap();
        symlink(&root, class.join("test-usb")).unwrap();
        assert!(run().ends_with(r#""status":"invalid"}"#));
        for bad in ["", ".", "../usb", "/etc/passwd", "a b", "USB;true"] {
            assert!(report(&class, &devices, bad).is_err());
        }
        fs::remove_dir_all(root).unwrap();
    }
}
