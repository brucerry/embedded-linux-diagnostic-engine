//! Read the cached speed of one selected USB device; no usbfs access.
use crate::sysfs::{attribute_status, bounded_text};
use std::{
    fs,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
    thread,
    time::Duration,
};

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

fn directory(sys: &Path, device: &str) -> Result<(PathBuf, u64, u64), &'static str> {
    let link = sys.join("bus/usb/devices").join(device);
    let path = link.canonicalize().map_err(attribute_status)?;
    if !path.starts_with(sys.join("devices")) || path.file_name() != Some(device.as_ref()) {
        return Err("invalid");
    }
    let meta = fs::symlink_metadata(&path).map_err(attribute_status)?;
    if !meta.is_dir() {
        return Err("invalid");
    }
    Ok((path, meta.dev(), meta.ino()))
}

#[derive(Debug, Eq, PartialEq)]
struct UsbRegistration {
    directory: (PathBuf, u64, u64),
    bus: u16,
    address: u16,
}

fn registration(sys: &Path, name: &str) -> Result<UsbRegistration, &'static str> {
    let dir = directory(sys, name)?;
    let parse = |attr: &str| -> Result<u16, &'static str> {
        let val = bounded_text(&dir.0.join(attr))?;
        let n: u16 = val.parse().map_err(|_| "invalid")?;
        if n == 0 || n.to_string() != val {
            return Err("invalid");
        }
        Ok(n)
    };
    let bus = parse("busnum")?;
    let address = parse("devnum")?;
    if name
        .split_once('-')
        .and_then(|(n, _)| n.parse::<u16>().ok())
        != Some(bus)
        || address > 127
    {
        return Err("invalid");
    }
    if directory(sys, name)? != dir {
        return Err("changed");
    }
    Ok(UsbRegistration {
        directory: dir,
        bus,
        address,
    })
}

// Only compares the kernel registration observed within one bounded run.
fn read_window(sys: &Path, name: &str, ms: u64, pause: impl FnOnce()) -> Result<String, String> {
    if !selector(name) || !(1..=2000).contains(&ms) {
        return Err("expected one USB topology name and a window of 1..2000 ms".into());
    }
    let prefix = format!(
        r#"{{"schema_version":1,"kind":"usb_device_link_window","device":"{name}","requested_wait_ms":{ms},"throughput_measured":false"#
    );
    let refuse = |reason| format!(r#"{prefix},"status":"not_comparable","reason":"{reason}"}}"#);
    let selected = match registration(sys, name) {
        Ok(id) => id,
        Err(reason) => return Ok(refuse(reason)),
    };
    let sample = || {
        if registration(sys, name).as_ref() != Ok(&selected) {
            return Err("registration_changed_or_unavailable");
        }
        let value = bounded_text(&selected.directory.0.join("speed"))?;
        if registration(sys, name).as_ref() != Ok(&selected) {
            return Err("registration_changed_or_unavailable");
        }
        if speed(&value) {
            Ok(value)
        } else {
            Err("invalid")
        }
    };
    let first = match sample() {
        Ok(value) => value,
        Err(reason) => return Ok(refuse(reason)),
    };
    pause();
    let second = match sample() {
        Ok(value) => value,
        Err(reason) => return Ok(refuse(reason)),
    };
    Ok(format!(
        r#"{prefix},"status":"observed","continuity":"same_observed_sysfs_registration","before_mbps":"{first}","after_mbps":"{second}"}}"#
    ))
}

pub(crate) fn run_window(device: &str, ms: u64) -> Result<(), String> {
    println!(
        "{}",
        read_window(Path::new("/sys"), device, ms, || {
            thread::sleep(Duration::from_millis(ms))
        })?
    );
    Ok(())
}

fn report(sys: &Path, device: &str) -> Result<String, String> {
    if !selector(device) {
        return Err("expected a USB device topology name, such as 1-3.2".into());
    }
    let identify = || directory(sys, device);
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
    #[test]
    fn port_reuse_does_not_return_partial_speed() {
        let p = std::env::temp_dir().join(format!("eld-usb-window-{}", std::process::id()));
        let bus = p.join("bus/usb/devices");
        let device = p.join("devices/fixture/1-3.2");
        fs::create_dir_all(&bus).unwrap();
        fs::create_dir_all(&device).unwrap();
        symlink(&device, bus.join("1-3.2")).unwrap();
        fs::write(device.join("busnum"), "1\n").unwrap();
        fs::write(device.join("devnum"), "7\n").unwrap();
        fs::write(device.join("speed"), "480\n").unwrap();
        let stable = read_window(&p, "1-3.2", 1, || {
            fs::write(device.join("speed"), "12\n").unwrap();
        })
        .unwrap();
        assert!(stable.contains(r#""before_mbps":"480","after_mbps":"12""#));
        let replaced = read_window(&p, "1-3.2", 250, || {
            fs::write(device.join("devnum"), "8\n").unwrap();
        })
        .unwrap();
        assert!(replaced.contains(r#""reason":"registration_changed_or_unavailable""#));
        assert!(!replaced.contains("before_mbps") && !replaced.contains("after_mbps"));
        assert!(read_window(&p, "1-3.2", 0, || panic!("invalid wait started")).is_err());
        fs::remove_dir_all(p).unwrap();
    }
    #[test]
    fn reused_bus_address_with_new_directory_is_not_comparable() {
        let p = std::env::temp_dir().join(format!("eld-usb-recycled-{}", std::process::id()));
        let bus = p.join("bus/usb/devices");
        let device = p.join("devices/fixture/1-3.2");
        fs::create_dir_all(&bus).unwrap();
        fs::create_dir_all(&device).unwrap();
        symlink(&device, bus.join("1-3.2")).unwrap();
        let populate = |speed: &str| {
            fs::write(device.join("busnum"), "1\n").unwrap();
            fs::write(device.join("devnum"), "7\n").unwrap();
            fs::write(device.join("speed"), speed).unwrap();
        };
        populate("480\n");
        let old = fs::metadata(&device).unwrap().ino();
        let result = read_window(&p, "1-3.2", 50, || {
            // Keep the old inode allocated while replacing the object at the same path.
            fs::rename(&device, device.with_extension("detached")).unwrap();
            fs::create_dir(&device).unwrap();
            populate("12\n");
            assert_ne!(fs::metadata(&device).unwrap().ino(), old);
        })
        .unwrap();
        assert!(result.contains(r#""status":"not_comparable""#));
        assert!(result.contains(r#""reason":"registration_changed_or_unavailable""#));
        assert!(!result.contains("before_mbps") && !result.contains("after_mbps"));
        fs::remove_dir_all(p).unwrap();
    }
}
