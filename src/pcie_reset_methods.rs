//! Observe the kernel's ordered PCI reset-method labels without applying a reset.
use crate::pcie::bdf;
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn labels(raw: &str) -> Result<String, &'static str> {
    let mut seen = Vec::new();
    for label in raw.split_ascii_whitespace() {
        if seen.len() >= 16
            || label.len() > 32
            || !label.as_bytes()[0].is_ascii_lowercase()
            || !label
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
            || seen.contains(&label)
        {
            return Err("invalid");
        }
        seen.push(label);
    }
    Ok(format!(
        "[{}]",
        seen.into_iter()
            .map(json_string)
            .collect::<Vec<String>>()
            .join(",")
    ))
}

fn report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let registration = index.join(&id);
    let identity = || {
        let path = fs::canonicalize(&registration).map_err(attribute_status)?;
        if !path.starts_with(devices)
            || path.file_name().and_then(|n| n.to_str()) != Some(id.as_str())
        {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((path, meta.dev(), meta.ino()))
    };
    let device = json_string(&id);
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"kind":"pcie_reset_methods","device":{device},"status":"{status}","execution":"none"}}"#
        )
    };
    let before = match identity() {
        Ok(value) => value,
        Err(status) => return Ok(withheld(status)),
    };
    let observed = bounded_text(&before.0.join("reset_method")).and_then(|raw| labels(&raw));
    if identity().as_ref() != Ok(&before) {
        return Ok(withheld("changed"));
    }
    let methods = match observed {
        Ok(list) => format!(r#"{{"status":"observed","ordered_labels":{list}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pcie_reset_methods","device":{device},"status":"observed","execution":"none","reset_methods":{methods},"reset_effect":"not_assessed"}}"#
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
    fn preserves_order_and_separates_empty_policy_from_missing() {
        let root =
            std::env::temp_dir().join(format!("eld-pci-reset-policy-{}", std::process::id()));
        let devices = root.join("devices");
        let index = root.join("index");
        let id = "0000:01:00.0";
        let target = devices.join(id);
        fs::create_dir_all(&target).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&target, index.join(id)).unwrap();
        let field = target.join("reset_method");
        let sample = || report(&index, &devices, id).unwrap();
        assert!(sample().contains(r#""reset_methods":{"status":"unavailable"}"#));
        fs::write(&field, "flr bus\n").unwrap();
        let present = sample();
        assert!(present.contains(r#""ordered_labels":["flr","bus"]"#));
        assert!(present.contains(r#""execution":"none""#));
        assert_eq!(fs::read_to_string(&field).unwrap(), "flr bus\n");
        fs::write(&field, "").unwrap();
        assert!(sample().contains(r#""ordered_labels":[]"#));
        fs::write(&field, "flr flr").unwrap();
        assert!(sample().contains(r#""reset_methods":{"status":"invalid"}"#));
        fs::remove_file(&field).unwrap();
        symlink("/dev/null", &field).unwrap();
        assert!(sample().contains(r#""reset_methods":{"status":"invalid"}"#));
        assert!(report(&index, &devices, "0000:01:20.0").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
