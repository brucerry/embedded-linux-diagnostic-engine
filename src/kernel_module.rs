//! Passive labels of one explicitly selected kernel module, not device firmware.
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn module_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

fn field(root: &Path, name: &str, valid: impl FnOnce(&str) -> bool) -> String {
    match bounded_text(&root.join(name)) {
        Ok(value) if !value.is_empty() && valid(&value) => {
            format!(r#"{{"status":"observed","value":{}}}"#, json_string(&value))
        }
        Ok(_) => r#"{"status":"invalid"}"#.to_owned(),
        Err(state) => format!(r#"{{"status":"{state}"}}"#),
    }
}

fn report(root: &Path, name: &str) -> Result<String, String> {
    if !module_name(name) {
        return Err("expected one literal kernel module name, such as xhci_pci".into());
    }
    let path = root.join(name);
    let identity = || {
        let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((meta.dev(), meta.ino()))
    };
    let name = json_string(name);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"kernel_module_labels","module":{name},"status":"{state}"}}"#
        )
    };
    let before = match identity() {
        Ok(v) => v,
        Err(state) => return Ok(withheld(state)),
    };
    let version = field(&path, "version", |s| {
        s.bytes().all(|b| b.is_ascii_graphic() || b == b' ')
    });
    let source = field(&path, "srcversion", |s| {
        s.bytes().all(|b| b.is_ascii_hexdigit())
    });
    if identity() != Ok(before) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"kernel_module_labels","module":{name},"status":"observed","version":{version},"source_checksum":{source}}}"#
    ))
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    println!("{}", report(Path::new("/sys/module"), name)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selected_module_labels_are_independent_and_paths_are_not_followed() {
        let root = std::env::temp_dir().join(format!("eld-module-labels-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let path = root.join("example");
        assert!(report(&root, "example")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        assert!(report(&root, "../example").is_err());
        fs::create_dir(&path).unwrap();
        fs::write(path.join("version"), b"2.13\n").unwrap();
        let got = report(&root, "example").unwrap();
        assert!(got.contains(r#""version":{"status":"observed","value":"2.13"}"#));
        assert!(got.contains(r#""source_checksum":{"status":"unavailable"}"#));
        fs::write(path.join("srcversion"), b"AA123ab\n").unwrap();
        assert!(report(&root, "example")
            .unwrap()
            .contains(r#""source_checksum":{"status":"observed","value":"AA123ab"}"#));
        fs::write(path.join("srcversion"), b"prefix/0123\n").unwrap();
        assert!(report(&root, "example")
            .unwrap()
            .contains(r#""source_checksum":{"status":"invalid"}"#));
        std::os::unix::fs::symlink(path, root.join("alias")).unwrap();
        let alias = report(&root, "alias").unwrap();
        assert!(alias.contains(r#""status":"invalid""#));
        assert!(!alias.contains("2.13"));
        fs::remove_dir_all(root).unwrap();
    }
}
