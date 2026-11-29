use std::fs::{self, File};
use std::io::Read;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

fn connector_name(name: &str) -> bool {
    let digits = |text: &str| !text.is_empty() && text.bytes().all(|byte| byte.is_ascii_digit());
    let (card, rest) = match name
        .strip_prefix("card")
        .and_then(|name| name.split_once("-HDMI-"))
    {
        Some(parts) => parts,
        None => return false,
    };
    let (kind, number) = match rest.split_once('-') {
        Some(parts) => parts,
        None => return false,
    };
    digits(card) && matches!(kind, "A" | "B") && digits(number)
}

fn read_attribute(connector: &Path, name: &str) -> Result<String, String> {
    let path = connector.join(name);
    let error = |error: std::io::Error| format!("cannot read DRM {name}: {error}");
    if !fs::symlink_metadata(&path).map_err(error)?.is_file() {
        return Err(format!("DRM {name} is not a regular sysfs attribute"));
    }
    let mut value = String::new();
    File::open(path)
        .map_err(error)?
        .take(16_385)
        .read_to_string(&mut value)
        .map_err(error)?;
    if value.len() > 16_384
        || !value
            .bytes()
            .all(|byte| byte == b'\n' || byte == b' ' || byte.is_ascii_graphic())
    {
        return Err(format!("invalid DRM {name} data"));
    }
    Ok(value)
}

fn observe(root: &Path, connector: &str) -> Result<(String, String, String), String> {
    if !connector_name(connector) {
        return Err("HDMI requires a connector name such as 'card0-HDMI-A-1'".into());
    }
    let path = root.join(connector);
    let status = read_attribute(&path, "status")?;
    let enabled = read_attribute(&path, "enabled")?;
    let modes = read_attribute(&path, "modes")?;
    Ok((status, enabled, modes))
}

pub(crate) fn status(connector: &str) -> Result<(), String> {
    let (status, enabled, modes) = observe(Path::new("/sys/class/drm"), connector)?;
    report_line!("HDMI connector (read-only DRM sysfs)");
    report_line!("Connector: {connector}");
    report_line!("Connection status: {}", status.trim());
    report_line!("Encoder status: {}", enabled.trim());
    if modes.trim().is_empty() {
        report_line!("Advertised modes: none");
    } else {
        report_line!("Advertised modes:");
        for mode in modes.lines() {
            report_line!("  {mode}");
        }
    }
    report_line!("Active timing is unavailable from these connector attributes.");
    Ok(())
}

/// A bounded observation for controllers that must not parse the human report.
fn connector_report(sys: &Path, connector: &str) -> Result<String, String> {
    use crate::sysfs::{attribute_status, bounded_text, open_attribute};
    if connector.len() > 32 || !connector_name(connector) {
        return Err("expected one explicit HDMI connector name".into());
    }
    let identify = || {
        let path =
            fs::canonicalize(sys.join("class/drm").join(connector)).map_err(attribute_status)?;
        if !path.starts_with(sys.join("devices")) || path.file_name() != Some(connector.as_ref()) {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((path, meta.dev(), meta.ino()))
    };
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"hdmi_connector_observation","connector":"{connector}","scope":"selected_drm_attributes_only""#
    );
    let withheld = |status| format!(r#"{prefix},"status":"{status}"}}"#);
    let selected = match identify() {
        Ok(value) => value,
        Err(state) => return Ok(withheld(state)),
    };
    let sample = || {
        let link = bounded_text(&selected.0.join("status"))?;
        let encoder = bounded_text(&selected.0.join("enabled"))?;
        if !matches!(link.as_str(), "connected" | "disconnected" | "unknown")
            || !matches!(encoder.as_str(), "enabled" | "disabled")
        {
            return Err("invalid");
        }
        let mut modes = String::new();
        open_attribute(&selected.0.join("modes"))
            .map_err(attribute_status)?
            .take(4097)
            .read_to_string(&mut modes)
            .map_err(attribute_status)?;
        if modes.len() > 4096 {
            return Err("invalid");
        }
        let names: Vec<_> = modes.lines().collect();
        if names.len() > 64
            || names.iter().any(|name| {
                name.is_empty()
                    || name.len() > 32
                    || !name.bytes().all(|c| c == b' ' || c.is_ascii_graphic())
            })
        {
            return Err("invalid");
        }
        // Escaping output even when the kernel usually returns conventional names.
        let names = names
            .iter()
            .map(|name| crate::pcie_health::json_string(name))
            .collect::<Vec<_>>()
            .join(",");
        Ok(format!(
            r#"{prefix},"status":"observed","connection":"{link}","encoder":"{encoder}","advertised_modes":[{names}],"active_timing":"not_assessed"}}"#
        ))
    };
    let observation = sample();
    if identify() != Ok(selected) {
        return Ok(withheld("changed"));
    }
    Ok(observation.unwrap_or_else(withheld))
}

pub(crate) fn connector(connector: &str) -> Result<(), String> {
    println!("{}", connector_report(Path::new("/sys"), connector)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn controller_snapshot_confines_path_and_refuses_invalid_attributes() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-hdmi-json-{}", std::process::id()));
        let connector = "card0-HDMI-A-1";
        let target = root.join("devices/drm").join(connector);
        let class = root.join("class/drm");
        fs::create_dir_all(&target).unwrap();
        fs::create_dir_all(&class).unwrap();
        symlink(&target, class.join(connector)).unwrap();
        fs::write(target.join("status"), "disconnected\n").unwrap();
        fs::write(target.join("enabled"), "disabled\n").unwrap();
        fs::write(target.join("modes"), "").unwrap();
        let snapshot = connector_report(&root, connector).unwrap();
        assert!(snapshot.contains(r#""status":"observed","connection":"disconnected""#));
        assert!(snapshot.contains(r#""advertised_modes":[],"active_timing":"not_assessed""#));
        fs::write(target.join("modes"), "\x1b[0m\n").unwrap();
        assert!(connector_report(&root, connector)
            .unwrap()
            .contains(r#""status":"invalid""#));
        assert!(connector_report(&root, "card0-HDMI-A-2")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        assert!(connector_report(&root, "../card0-HDMI-A-1").is_err());
        fs::remove_file(class.join(connector)).unwrap();
        symlink(&class, class.join(connector)).unwrap();
        assert!(connector_report(&root, connector)
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn fixture_observes_only_named_hdmi_connector_attributes() {
        let root = std::env::temp_dir().join(format!("benchmark-drm-{}", std::process::id()));
        let connector = "card0-HDMI-A-1";
        let path = root.join(connector);
        fs::create_dir_all(&path).unwrap();
        fs::write(path.join("status"), "connected\n").unwrap();
        fs::write(path.join("enabled"), "enabled\n").unwrap();
        fs::write(path.join("modes"), "1920x1080\n1280x720\n").unwrap();
        let result = observe(&root, connector);
        let invalid = observe(&root, "../card0-HDMI-A-1");
        fs::write(path.join("modes"), "\x1b[31m\n").unwrap();
        let malformed = observe(&root, connector);
        fs::remove_dir_all(root).unwrap();
        assert_eq!(
            result.unwrap(),
            (
                "connected\n".into(),
                "enabled\n".into(),
                "1920x1080\n1280x720\n".into()
            )
        );
        assert!(invalid.is_err());
        assert!(malformed.is_err());
    }
}
