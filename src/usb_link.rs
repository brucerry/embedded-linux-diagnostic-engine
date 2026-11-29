//! Read the cached speed of one selected USB device; no usbfs access.
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn selector(value: &str) -> bool {
    if value.len() > 48 {
        return false;
    }
    let positive = |part: &str| {
        !part.starts_with('0')
            && part.bytes().all(|b| b.is_ascii_digit())
            && part.parse::<u16>().map_or(false, |n| n > 0)
    };
    match value.split_once('-') {
        Some((bus, ports)) => positive(bus) && ports.split('.').all(positive),
        None => false,
    }
}

fn speed(value: &str) -> bool {
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    value.len() <= 16
        && match value.split_once('.') {
            Some((whole, fraction)) => digits(whole) && digits(fraction),
            None => digits(value),
        }
}

fn report(sys: &Path, device: &str) -> Result<String, String> {
    if !selector(device) {
        return Err("expected a USB device topology name, such as 1-3.2".into());
    }
    let link = sys.join("bus/usb/devices").join(device);
    let identify = || {
        let path = link.canonicalize().map_err(attribute_status)?;
        if !path.starts_with(sys.join("devices")) || path.file_name() != Some(device.as_ref()) {
            return Err("invalid");
        }
        let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !meta.is_dir() {
            return Err("invalid");
        }
        Ok((path, meta.dev(), meta.ino()))
    };
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"usb_device_link","device":"{device}","scope":"kernel_reported_speed_only""#
    );
    let withheld = |state| format!(r#"{prefix},"status":"{state}"}}"#);
    let id = match identify() {
        Ok(value) => value,
        Err(state) => return Ok(withheld(state)),
    };
    let found = bounded_text(&id.0.join("speed"));
    if identify() != Ok(id) {
        return Ok(withheld("changed"));
    }
    Ok(match found {
        Ok(value) if speed(&value) => format!(
            r#"{prefix},"status":"observed","speed_mbps":"{value}","throughput_measured":false}}"#
        ),
        Ok(_) => withheld("invalid"),
        Err(state) => withheld(state),
    })
}

pub(crate) fn run(device: &str) -> Result<(), String> {
    println!("{}", report(Path::new("/sys"), device)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn selected_device_only_and_decimal_speed_preserved() {
        let p = std::env::temp_dir().join(format!("eld-usb-link-{}", std::process::id()));
        let sys = p.join("bus/usb/devices");
        let device = p.join("devices/fixture/1-3.2");
        fs::create_dir_all(&sys).unwrap();
        fs::create_dir_all(&device).unwrap();
        symlink(&device, sys.join("1-3.2")).unwrap();
        fs::write(device.join("speed"), "1.5\n").unwrap();
        let hit = report(&p, "1-3.2").unwrap();
        assert!(hit.contains(r#""speed_mbps":"1.5""#));
        assert!(hit.contains(r#""throughput_measured":false"#));
        assert!(report(&p, "1-3")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        for name in ["../x", "usb1", "1-3.2:1.0", "01-1", "1-0", "1-2."] {
            assert!(report(&p, name).is_err());
        }
        fs::write(device.join("speed"), "12 MB\n").unwrap();
        assert!(report(&p, "1-3.2")
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::remove_dir_all(p).unwrap();
    }
}
