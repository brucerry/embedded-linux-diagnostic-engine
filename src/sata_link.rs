//! Read selected libata link attributes without issuing storage commands.
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn selector(name: &str) -> bool {
    let Some(id) = name.strip_prefix("link") else {
        return false;
    };
    let number = |part: &str| {
        !part.is_empty()
            && part.len() <= 10
            && (part.len() == 1 || !part.starts_with('0'))
            && part.bytes().all(|b| b.is_ascii_digit())
            && part.parse::<u32>().is_ok()
    };
    match id.split_once('.') {
        Some((port, multiplier)) => number(port) && number(multiplier),
        None => number(id),
    }
}

fn field(path: &Path) -> String {
    let state = match bounded_text(path) {
        Ok(value) => match value.as_str() {
            "<unknown>" => "unavailable",
            "1.5 Gbps" | "3.0 Gbps" | "6.0 Gbps" => {
                return format!(
                    r#"{{"status":"observed","gbps":"{}"}}"#,
                    value.trim_end_matches(" Gbps")
                );
            }
            _ => "invalid",
        },
        Err(state) => state,
    };
    format!(r#"{{"status":"{state}"}}"#)
}

fn observe(sys: &Path, link: &str) -> Result<String, String> {
    if !selector(link) {
        return Err("expected a canonical libata link such as link1 or link1.0".into());
    }
    let entry = sys.join("class/ata_link").join(link);
    let identify = || {
        let path = entry.canonicalize().map_err(attribute_status)?;
        if !path.starts_with(sys.join("devices")) || path.file_name() != Some(link.as_ref()) {
            return Err("invalid");
        }
        let info = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !info.is_dir() {
            return Err("invalid");
        }
        Ok((path, info.dev(), info.ino()))
    };
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"sata_link_speed","link":"{link}","scope":"libata_sysfs_attributes_only""#
    );
    let withheld = |state| format!(r#"{prefix},"status":"{state}"}}"#);
    let id = match identify() {
        Ok(id) => id,
        Err(state) => return Ok(withheld(state)),
    };
    let negotiated = field(&id.0.join("sata_spd"));
    let software = field(&id.0.join("sata_spd_limit"));
    let hardware = field(&id.0.join("hw_sata_spd_limit"));
    if identify() != Ok(id) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{prefix},"status":"observed","negotiated":{negotiated},"software_limit":{software},"hardware_limit":{hardware},"throughput_measured":false}}"#
    ))
}

pub(crate) fn run(link: &str) -> Result<(), String> {
    println!("{}", observe(Path::new("/sys"), link)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn selected_link_keeps_reported_speed_and_limits_separate() {
        let root = std::env::temp_dir().join(format!("eld-sata-link-{}", std::process::id()));
        let class = root.join("class/ata_link");
        let node = root.join("devices/ata/link1.0");
        fs::create_dir_all(&class).unwrap();
        fs::create_dir_all(&node).unwrap();
        symlink(&node, class.join("link1.0")).unwrap();
        fs::write(node.join("sata_spd"), "6.0 Gbps\n").unwrap();
        fs::write(node.join("sata_spd_limit"), "<unknown>\n").unwrap();
        fs::write(node.join("hw_sata_spd_limit"), "3.0 Gbps\n").unwrap();
        let row = observe(&root, "link1.0").unwrap();
        assert!(row.contains(r#""negotiated":{"status":"observed","gbps":"6.0"}"#));
        assert!(row.contains(r#""software_limit":{"status":"unavailable"}"#));
        assert!(row.contains(r#""hardware_limit":{"status":"observed","gbps":"3.0"}"#));
        assert!(row.contains(r#""throughput_measured":false"#));
        assert!(observe(&root, "link9")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        symlink(&node, class.join("link2")).unwrap();
        assert!(observe(&root, "link2")
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::write(node.join("sata_spd"), "0.0 Gbps\n").unwrap();
        assert!(observe(&root, "link1.0")
            .unwrap()
            .contains(r#""negotiated":{"status":"invalid"}"#));
        for bad in ["link01", "../link1", "link1.", "link1.00", "link4294967296"] {
            assert!(observe(&root, bad).is_err());
        }
        fs::remove_dir_all(root).unwrap();
    }
}
