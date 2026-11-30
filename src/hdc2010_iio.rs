//! Read the selected driver-owned IIO sensor; never access the raw I2C bus.
use crate::{common::Deadline, hdc2010_iio_calibration as conversion, sysfs};

use std::fs;
use std::io::Read;
use std::os::unix::fs::MetadataExt;
use std::path::Path;

fn observe(
    root: &Path,
    backing: &Path,
    device: &str,
    deadline: Deadline,
    before_recheck: impl FnOnce(),
) -> Result<(f64, f64), &'static str> {
    let check = || deadline.check().map_err(|_| "IIO sample deadline expired");
    let n = device.strip_prefix("iio:device").ok_or("invalid device")?;
    if !sysfs::name_digits(n) || n.parse::<u32>().map_or(true, |v| v.to_string() != n) {
        return Err("invalid device");
    }
    check()?;
    let selected = root.join(device);
    let actual = selected.canonicalize().map_err(sysfs::attribute_status)?;
    if !actual.starts_with(backing) || actual.file_name().and_then(|x| x.to_str()) != Some(device) {
        return Err("unexpected device backing path");
    }
    let snapshot = || {
        fs::metadata(&actual)
            .map_err(sysfs::attribute_status)
            .and_then(|m| {
                if m.is_dir() {
                    Ok((m.dev(), m.ino()))
                } else {
                    Err("invalid device directory")
                }
            })
    };
    let before = snapshot()?;
    let line = |name| -> Result<String, &'static str> {
        check()?;
        let mut buf = String::new();
        sysfs::open_attribute(&actual.join(name))
            .map_err(sysfs::attribute_status)?
            .take(65)
            .read_to_string(&mut buf)
            .map_err(sysfs::attribute_status)?;
        check()?;
        if buf.len() > 64 || !buf.ends_with('\n') || buf[..buf.len() - 1].contains('\n') {
            return Err("invalid IIO attribute");
        }
        Ok(buf)
    };
    let observed = line("name")?;
    if observed != "hdc2010\n" {
        return Err("unexpected sensor identity");
    }
    let ts = line("in_temp_scale")?;
    let offset = line("in_temp_offset")?;
    let hs = line("in_humidityrelative_scale")?;
    let tr = line("in_temp_raw")?;
    let hr = line("in_humidityrelative_raw")?;
    before_recheck();
    if snapshot()? != before
        || selected.canonicalize().map_err(sysfs::attribute_status)? != actual
        || line("name")? != observed
    {
        return Err("selected IIO device changed");
    }
    check()?;
    conversion::convert(observed.trim_end(), &tr, &ts, &offset, &hr, &hs)
}

pub(crate) fn report(device: &str, deadline: Deadline) -> Result<String, String> {
    report_at(
        Path::new("/sys/bus/iio/devices"),
        Path::new("/sys/devices"),
        device,
        deadline,
    )
}

fn report_at(
    root: &Path,
    backing: &Path,
    device: &str,
    deadline: Deadline,
) -> Result<String, String> {
    let (tc, rh) = observe(root, backing, device, deadline, || {})?;
    Ok(format!(
        concat!(
            r#"{{"schema_version":1,"kind":"iio_humidity_temperature","source":"linux_iio_sysfs","#,
            r#""device":"{device}","driver_family":"hdc2010","physical_part_verified":false,"#,
            r#""sample_relation":"separate_reads","temperature_c":{tc:.2},"relative_humidity_pct":{rh:.2}}}"#
        ),
        device = device,
        tc = tc,
        rh = rh
    ))
}

#[test]
fn sysfs_fixture_rejects_alias_escape_missing_and_wrong_sensor() {
    use std::os::unix::fs::symlink;
    let root = std::env::temp_dir().join(format!("eld-iio-hdc-fixture-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let deadline = Deadline::after(std::time::Duration::from_secs(5));
    let bus = root.join("bus");
    let backing = root.join("devices");
    let dev = backing.join("iio:device2");
    fs::create_dir_all(&dev).unwrap();
    fs::create_dir(&bus).unwrap();
    symlink(&dev, bus.join("iio:device2")).unwrap();
    let f = |name, data| fs::write(dev.join(name), data).unwrap();
    f("name", "hdc2010\n");
    assert_eq!(
        observe(&bus, &backing, "iio:device2", deadline, || {}),
        Err("unavailable")
    );
    f("in_temp_scale", "2.517700195\n");
    f("in_temp_offset", "-15887.515151\n");
    f("in_humidityrelative_scale", "1.525878906\n");
    f("in_temp_raw", "32768\n");
    f("in_humidityrelative_raw", "32768\n");
    let (t, h) = observe(&bus, &backing, "iio:device2", deadline, || {}).unwrap();
    assert!((t - 42.5).abs() < 1e-4 && (h - 50.0).abs() < 1e-4);
    assert_eq!(
        observe(&bus, &backing, "iio:device02", deadline, || {}),
        Err("invalid device")
    );
    assert_eq!(
        observe(
            &bus,
            &root.join("different"),
            "iio:device2",
            deadline,
            || {}
        ),
        Err("unexpected device backing path")
    );
    let report = report_at(&bus, &backing, "iio:device2", deadline).unwrap();
    assert_eq!(
        report,
        concat!(
            r#"{"schema_version":1,"kind":"iio_humidity_temperature","source":"linux_iio_sysfs","#,
            r#""device":"iio:device2","driver_family":"hdc2010","physical_part_verified":false,"#,
            r#""sample_relation":"separate_reads","temperature_c":42.50,"relative_humidity_pct":50.00}"#
        )
    );
    let expired = Deadline::after(std::time::Duration::ZERO);
    assert_eq!(
        report_at(&bus, &backing, "iio:device2", expired),
        Err("IIO sample deadline expired".into())
    );
    assert_eq!(
        observe(&bus, &backing, "iio:device2", deadline, || f(
            "name",
            "replacement\n"
        )),
        Err("selected IIO device changed")
    );
    f("name", "hdc2010\n");
    fs::rename(dev.join("in_temp_raw"), dev.join("alias-target")).unwrap();
    symlink("alias-target", dev.join("in_temp_raw")).unwrap();
    assert_eq!(
        observe(&bus, &backing, "iio:device2", deadline, || {}),
        Err("invalid")
    );
    f("name", "other\n");
    assert_eq!(
        observe(&bus, &backing, "iio:device2", deadline, || {}),
        Err("unexpected sensor identity")
    );
    fs::remove_dir_all(root).unwrap();
}
