//! Read one registered Linux I2C logical adapter label, never probing a bus.
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn report(sys: &Path, bus: u32) -> String {
    let key = format!("i2c-{bus}");
    let link = sys.join("bus/i2c/devices").join(&key);
    let identify = || {
        let path = link.canonicalize().map_err(attribute_status)?;
        if !path.starts_with(sys.join("devices")) || path.file_name() != Some(key.as_ref()) {
            return Err("invalid");
        }
        let md = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !md.is_dir() {
            return Err("invalid");
        }
        Ok((path, md.dev(), md.ino()))
    };
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"i2c_adapter_label","bus":{bus},"scope":"logical_adapter_metadata_only","status":"{state}"}}"#
        )
    };
    let identity = match identify() {
        Ok(v) => v,
        Err(state) => return withheld(state),
    };
    let name = match bounded_text(&identity.0.join("name")) {
        Ok(value)
            if !value.is_empty() && value.bytes().all(|b| b.is_ascii_graphic() || b == b' ') =>
        {
            format!(r#"{{"status":"observed","value":{}}}"#, json_string(&value))
        }
        Ok(_) => r#"{"status":"invalid"}"#.into(),
        Err(state) => format!(r#"{{"status":"{state}"}}"#),
    };
    if identify() != Ok(identity) {
        return withheld("changed");
    }
    format!(
        r#"{{"schema_version":1,"kind":"i2c_adapter_label","bus":{bus},"scope":"logical_adapter_metadata_only","status":"observed","name":{name}}}"#
    )
}

pub(crate) fn run(bus: u32) {
    println!("{}", report(Path::new("/sys"), bus));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn only_the_selected_adapter_label_is_read() {
        let base = std::env::temp_dir().join(format!("eld-i2c-label-{}", std::process::id()));
        let bus = base.join("bus/i2c/devices");
        let node = base.join("devices/fixture/i2c-7");
        fs::create_dir_all(&bus).unwrap();
        fs::create_dir_all(&node).unwrap();
        symlink(&node, bus.join("i2c-7")).unwrap();
        fs::write(node.join("name"), "test adapter \"seven\"\n").unwrap();
        let data = report(&base, 7);
        assert!(data.contains(r#""value":"test adapter \"seven\"""#));
        assert!(report(&base, 8).contains(r#""status":"unavailable""#));
        symlink(&node, bus.join("i2c-6")).unwrap();
        assert!(report(&base, 6).contains(r#""status":"invalid""#));
        fs::remove_file(node.join("name")).unwrap();
        assert!(report(&base, 7).contains(r#""name":{"status":"unavailable"}"#));
        fs::remove_dir_all(base).unwrap();
    }
}
