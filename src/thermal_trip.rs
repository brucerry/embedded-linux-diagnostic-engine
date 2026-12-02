//! Read the policy labels for one explicitly selected Linux thermal trip.
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text, name_digits};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

pub(crate) const MAX_TRIP: u64 = 4095;

fn observed<T>(value: Result<T, &'static str>, format_value: impl FnOnce(T) -> String) -> String {
    match value {
        Ok(value) => format!(r#"{{"status":"observed","value":{}}}"#, format_value(value)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

const KERNEL_TEMP_INVALID: i32 = -274_000;

fn millidegrees(path: &Path, threshold: bool) -> String {
    observed(
        bounded_text(path).and_then(|raw| {
            if !name_digits(raw.strip_prefix('-').unwrap_or(&raw)) {
                return Err("invalid");
            }
            let value = raw.parse::<i32>().map_err(|_| "invalid")?;
            if threshold && value == KERNEL_TEMP_INVALID {
                return Err("invalid");
            }
            Ok(value)
        }),
        |value| json_string(&value.to_string()),
    )
}

fn report(class: &Path, devices: &Path, zone: &str, trip: u64) -> Result<String, String> {
    let index = zone.strip_prefix("thermal_zone").unwrap_or("");
    if index.len() > 7 || !name_digits(index) || (index.len() > 1 && index.starts_with('0')) {
        return Err("expected a canonical thermal_zoneN".to_owned());
    }
    if trip > MAX_TRIP {
        return Err("thermal trip index outside supported range".to_owned());
    }
    let entry = class.join(zone);
    let identify = || {
        let p = fs::canonicalize(&entry).map_err(attribute_status)?;
        if !p.starts_with(devices) || p.file_name().and_then(|s| s.to_str()) != Some(zone) {
            return Err("invalid");
        }
        let m = fs::symlink_metadata(&p).map_err(attribute_status)?;
        if !m.is_dir() {
            return Err("invalid");
        }
        Ok((p, m.dev(), m.ino()))
    };
    let header = format!(
        r#"{{"schema_version":1,"kind":"linux_thermal_trip","zone":"{zone}","trip":{trip},"scope":"kernel_trip_attributes_only","sample_relation":"separate_reads","state_change":"none""#
    );
    let base = |status| format!(r#"{header},"status":"{status}"}}"#);
    let initial = match identify() {
        Ok(id) => id,
        Err(status) => return Ok(base(status)),
    };
    let get = |suffix| initial.0.join(format!("trip_point_{trip}_{suffix}"));
    let kind = observed(
        bounded_text(&get("type")).and_then(|s| {
            if !s.is_empty() && s.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
                Ok(s)
            } else {
                Err("invalid")
            }
        }),
        |s| json_string(&s),
    );
    let threshold = millidegrees(&get("temp"), true);
    let hysteresis = millidegrees(&get("hyst"), false);
    if identify().ok().as_ref() != Some(&initial) {
        return Ok(base("changed"));
    }
    Ok(format!(
        r#"{header},"status":"zone_observed","type":{kind},"temperature_millicelsius":{threshold},"hysteresis_millicelsius":{hysteresis}}}"#
    ))
}

pub(crate) fn run(zone: &str, trip: u64) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/class/thermal"),
            Path::new("/sys/devices"),
            zone,
            trip
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn selected_trip_keeps_zero_signed_missing_and_invalid_distinct() {
        let root = std::env::temp_dir().join(format!("eld-thermal-trip-{}", std::process::id()));
        let class = root.join("class");
        let devices = root.join("devices");
        let zone = devices.join("virtual/thermal/thermal_zone0");
        fs::create_dir_all(&class).unwrap();
        fs::create_dir_all(&zone).unwrap();
        symlink(&zone, class.join("thermal_zone0")).unwrap();
        fs::write(zone.join("trip_point_2_type"), "passive\n").unwrap();
        fs::write(zone.join("trip_point_2_temp"), "-500\n").unwrap();
        fs::write(zone.join("trip_point_2_hyst"), "0\n").unwrap();
        let get = || report(&class, &devices, "thermal_zone0", 2).unwrap();
        let good = get();
        assert!(good.contains(r#""type":{"status":"observed","value":"passive"}"#));
        assert!(good.contains(r#""temperature_millicelsius":{"status":"observed","value":"-500"}"#));
        assert!(good.contains(r#""hysteresis_millicelsius":{"status":"observed","value":"0"}"#));
        assert!(!report(&class, &devices, "thermal_zone0", 1)
            .unwrap()
            .contains("passive"));
        fs::remove_file(zone.join("trip_point_2_hyst")).unwrap();
        assert!(get().contains(r#""hysteresis_millicelsius":{"status":"unavailable"}"#));
        symlink(
            zone.join("trip_point_2_temp"),
            zone.join("trip_point_2_hyst"),
        )
        .unwrap();
        assert!(get().contains(r#""hysteresis_millicelsius":{"status":"invalid"}"#));
        fs::write(zone.join("trip_point_2_temp"), "-274000\n").unwrap();
        assert!(get().contains(r#""temperature_millicelsius":{"status":"invalid"}"#));
        assert!(!get().contains("-274000"));
        fs::write(zone.join("trip_point_2_temp"), "2147483648\n").unwrap();
        assert!(get().contains(r#""temperature_millicelsius":{"status":"invalid"}"#));
        assert!(report(&class, &devices, "thermal_zone00", 0).is_err());
        assert!(report(&class, &devices, "../thermal_zone0", 0).is_err());
        assert!(report(&class, &devices, "thermal_zone0", 4096).is_err());
        assert!(report(&class, &devices, "thermal_zone1", 0)
            .unwrap()
            .contains(r#""status":"unavailable""#));
        symlink(&zone, class.join("thermal_zone1")).unwrap();
        assert!(report(&class, &devices, "thermal_zone1", 0)
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }
}
