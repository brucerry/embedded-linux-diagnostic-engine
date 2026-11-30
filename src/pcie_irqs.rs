//! Inspect only the IRQ labels Linux exposes for one selected PCI function.
use crate::{
    pcie::bdf,
    sysfs::{attribute_status, bounded_text},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

const MAX_VECTORS: usize = 1024;
const MAX_IRQ: u32 = i32::MAX as u32;

fn irq(text: &str) -> Result<u32, &'static str> {
    let value = text.parse::<u32>().map_err(|_| "invalid")?;
    (value <= MAX_IRQ && value.to_string() == text)
        .then_some(value)
        .ok_or("invalid")
}

fn dir_identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let meta = fs::symlink_metadata(path).map_err(attribute_status)?;
    meta.is_dir()
        .then_some((meta.dev(), meta.ino()))
        .ok_or("invalid")
}

fn vectors(path: &Path) -> Result<Vec<(u32, &'static str)>, &'static str> {
    let before = dir_identity(path)?;
    let mut rows = Vec::new();
    for entry in fs::read_dir(path).map_err(attribute_status)? {
        if rows.len() >= MAX_VECTORS {
            return Err("limit_exceeded");
        }
        let entry = entry.map_err(attribute_status)?;
        let name = entry.file_name();
        let number = irq(name.to_str().ok_or("invalid")?)?;
        if number == 0 {
            return Err("invalid");
        }
        let mode = match bounded_text(&entry.path())?.as_str() {
            "msi" => "msi",
            "msix" => "msix",
            _ => return Err("invalid"),
        };
        rows.push((number, mode));
    }
    if dir_identity(path).ok() != Some(before) {
        return Err("changed");
    }
    rows.sort_unstable_by_key(|r| r.0);
    if rows.windows(2).any(|w| w[0].0 == w[1].0) {
        return Err("changed");
    }
    Ok(rows)
}

fn status(s: &str) -> String {
    format!(r#"{{"status":"{s}"}}"#)
}

fn report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let path = index.join(&id);
    let resolve = || {
        let target = fs::canonicalize(&path).map_err(attribute_status)?;
        if !target.starts_with(devices)
            || target.file_name().and_then(|x| x.to_str()) != Some(id.as_str())
        {
            return Err("invalid");
        }
        let info = dir_identity(&target)?;
        Ok((target, info))
    };
    let result = (|| {
        let first = match resolve() {
            Ok(first) => first,
            Err(reason) => return status(reason),
        };
        let label = match bounded_text(&first.0.join("irq")).and_then(|x| irq(&x)) {
            Ok(0) => status("not_reported"),
            Ok(n) => format!(r#"{{"status":"observed","irq":{n}}}"#),
            Err(reason) => status(reason),
        };
        let path = first.0.join("msi_irqs");
        let a = vectors(&path);
        let b = vectors(&path);
        let msi = match (a, b) {
            (Ok(a), Ok(b)) if a == b => {
                let values = a
                    .iter()
                    .map(|(irq, mode)| format!(r#"{{"irq":{irq},"mode":"{mode}"}}"#))
                    .collect::<Vec<_>>()
                    .join(",");
                format!(r#"{{"status":"observed","vectors":[{values}]}}"#)
            }
            (Err(a), Err(b)) if a == b => status(a),
            _ => status("changed"),
        };
        if resolve().ok().as_ref() != Some(&first) {
            return status("changed");
        }
        format!(r#"{{"status":"observed","kernel_irq_label":{label},"msi_vectors":{msi}}}"#)
    })();
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_pci_irq_labels","device":"{id}","scope":"explicit_pci_function_only","result":{result}}}"#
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
    fn keeps_zero_missing_and_msi_types_distinct() {
        let root = std::env::temp_dir().join(format!("eld-pcie-irqs-{}", std::process::id()));
        let devices = root.join("devices");
        let index = root.join("index");
        let id = "0000:42:00.0";
        let dev = devices.join("root").join(id);
        fs::create_dir_all(&dev).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&dev, index.join(id)).unwrap();
        fs::write(dev.join("irq"), "0\n").unwrap();
        let sample = || report(&index, &devices, id).unwrap();
        let missing = sample();
        assert!(missing.contains(r#""kernel_irq_label":{"status":"not_reported"}"#));
        assert!(missing.contains(r#""msi_vectors":{"status":"unavailable"}"#));
        let msi = dev.join("msi_irqs");
        fs::create_dir(&msi).unwrap();
        fs::write(msi.join("999"), "msix\n").unwrap();
        fs::write(msi.join("7"), "msi\n").unwrap();
        fs::write(dev.join("irq"), "7\n").unwrap();
        let out = sample();
        assert!(out.contains(r#""vectors":[{"irq":7,"mode":"msi"},{"irq":999,"mode":"msix"}]"#));
        assert!(out.contains(r#""kernel_irq_label":{"status":"observed","irq":7}"#));
        fs::write(msi.join("07"), "msi\n").unwrap();
        assert!(sample().contains(r#""msi_vectors":{"status":"invalid"}"#));
        assert!(report(&index, &devices, "../42:00.0").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
