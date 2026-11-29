//! Read one explicitly selected hwmon temperature, fan-speed, power, or voltage attribute.
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn valid_sensor(sensor: &str) -> bool {
    let Some(n) = sensor.strip_prefix("hwmon") else {
        return false;
    };
    !n.is_empty()
        && n.len() <= 7
        && (n == "0" || !n.starts_with('0'))
        && n.bytes().all(|b| b.is_ascii_digit())
}

#[derive(Clone, Copy)]
pub(crate) enum Reading {
    Temperature,
    Fan,
    Power,
    Voltage,
}

fn report(
    index: &Path,
    devices: &Path,
    sensor: &str,
    channel: u64,
    reading: Reading,
) -> Result<String, String> {
    let minimum = if matches!(reading, Reading::Voltage) {
        0
    } else {
        1
    };
    if !valid_sensor(sensor) || !(minimum..=32).contains(&channel) {
        return Err(format!(
            "expected an explicit hwmon index and channel {minimum}–32"
        ));
    }
    let entry = index.join(sensor);
    let identify = || {
        let path = fs::canonicalize(&entry).map_err(attribute_status)?;
        if !path.starts_with(devices) || path.file_name().and_then(|s| s.to_str()) != Some(sensor) {
            return Err("invalid");
        }
        let stat = fs::symlink_metadata(&path).map_err(attribute_status)?;
        if !stat.is_dir() {
            return Err("invalid");
        }
        Ok((path, stat.dev(), stat.ino()))
    };
    let sensor = json_string(sensor);
    let (schema, kind, attr, unit) = match reading {
        Reading::Temperature => (2, "hwmon_temperature", "temp", "unknown"),
        Reading::Fan => (1, "hwmon_fan", "fan", "rpm"),
        Reading::Power => (1, "hwmon_power", "power", "microwatt"),
        Reading::Voltage => (1, "hwmon_voltage", "in", "millivolt"),
    };
    let base = |status| {
        format!(
            r#"{{"schema_version":{schema},"kind":"{kind}","sensor":{sensor},"channel":{channel},"status":"{status}"}}"#
        )
    };
    let initial = match identify() {
        Ok(value) => value,
        Err(status) => return Ok(base(status)),
    };
    let value = bounded_text(&initial.0.join(format!("{attr}{channel}_input"))).and_then(|raw| {
        let canonical = match reading {
            Reading::Temperature | Reading::Power | Reading::Voltage => {
                raw.parse::<i64>().map(|v| v.to_string())
            }
            Reading::Fan => raw.parse::<u64>().map(|v| v.to_string()),
        }
        .map_err(|_| "invalid")?;
        (raw == canonical).then_some(raw).ok_or("invalid")
    });
    if identify().ok().as_ref() != Some(&initial) {
        return Ok(base("changed"));
    }
    match value {
        Ok(v) => Ok(format!(
            r#"{{"schema_version":{schema},"kind":"{kind}","sensor":{sensor},"channel":{channel},"status":"observed","raw_value":"{v}","unit":"{unit}"}}"#
        )),
        Err(status) => Ok(base(status)),
    }
}

pub(crate) fn run(sensor: &str, channel: u64, reading: Reading) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/class/hwmon"),
            Path::new("/sys/devices"),
            sensor,
            channel,
            reading
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn voltage_accepts_channel_zero_and_preserves_signed_millivolts() {
        let root = std::env::temp_dir().join(format!("eld-hwmon-voltage-{}", std::process::id()));
        let index = root.join("class/hwmon");
        let devices = root.join("devices");
        let sensor = devices.join("hwmon0");
        fs::create_dir_all(&index).unwrap();
        fs::create_dir_all(&sensor).unwrap();
        symlink(&sensor, index.join("hwmon0")).unwrap();
        let path = sensor.join("in0_input");
        let observe = || report(&index, &devices, "hwmon0", 0, Reading::Voltage).unwrap();
        fs::write(&path, "-12000\n").unwrap();
        assert!(observe().contains(r#""raw_value":"-12000","unit":"millivolt""#));
        fs::write(&path, "0\n").unwrap();
        assert!(observe().contains(r#""raw_value":"0","unit":"millivolt""#));
        assert!(report(&index, &devices, "hwmon0", 0, Reading::Fan).is_err());
        assert!(report(&index, &devices, "hwmon0", 33, Reading::Voltage).is_err());
        fs::remove_file(&path).unwrap();
        assert!(observe().contains(r#""status":"unavailable""#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn selected_channel_keeps_zero_and_refuses_aliases_and_invalid_values() {
        let root = std::env::temp_dir().join(format!("eld-hwmon-temp-{}", std::process::id()));
        let devices = root.join("devices");
        let class = root.join("class");
        let sensor = devices.join("platform/example/power_supply/sensor/hwmon0");
        fs::create_dir_all(&sensor).unwrap();
        fs::create_dir_all(&class).unwrap();
        symlink(&sensor, class.join("hwmon0")).unwrap();
        fs::write(sensor.join("temp1_input"), "0\n").unwrap();
        fs::write(sensor.join("temp2_input"), "950\n").unwrap();
        fs::write(sensor.join("temp5_input"), "bad\n").unwrap();
        symlink(sensor.join("temp1_input"), sensor.join("temp3_input")).unwrap();
        let check =
            |channel| report(&class, &devices, "hwmon0", channel, Reading::Temperature).unwrap();
        assert!(check(1).contains(r#""status":"observed","raw_value":"0","unit":"unknown""#));
        assert!(check(2).contains(r#""status":"observed","raw_value":"950","unit":"unknown""#));
        assert!(!check(2).contains("millicelsius"));
        assert!(check(3).contains(r#""status":"invalid""#));
        assert!(check(4).contains(r#""status":"unavailable""#));
        assert!(check(5).contains(r#""status":"invalid""#));
        assert!(report(&class, &devices, "../hwmon0", 1, Reading::Temperature).is_err());
        assert!(report(&class, &devices, "hwmon00", 1, Reading::Temperature).is_err());
        assert!(report(&class, &devices, "hwmon0", 0, Reading::Temperature).is_err());
        let outside = root.join("outside/hwmon1");
        fs::create_dir_all(&outside).unwrap();
        fs::write(outside.join("temp1_input"), "42\n").unwrap();
        symlink(&outside, class.join("hwmon1")).unwrap();
        let withheld = report(&class, &devices, "hwmon1", 1, Reading::Temperature).unwrap();
        assert!(withheld.contains(r#""status":"invalid""#));
        assert!(!withheld.contains("raw_value"));
        fs::write(sensor.join("fan1_input"), "1250\n").unwrap();
        fs::write(sensor.join("fan2_input"), "0\n").unwrap();
        fs::write(sensor.join("fan4_input"), "-2\n").unwrap();
        symlink(sensor.join("fan1_input"), sensor.join("fan5_input")).unwrap();
        let fan = |channel| report(&class, &devices, "hwmon0", channel, Reading::Fan).unwrap();
        assert!(fan(1).contains(r#""kind":"hwmon_fan""#));
        assert!(fan(1).contains(r#""raw_value":"1250","unit":"rpm""#));
        assert!(fan(2).contains(r#""raw_value":"0","unit":"rpm""#));
        assert!(fan(3).contains(r#""status":"unavailable""#));
        assert!(fan(4).contains(r#""status":"invalid""#));
        assert!(fan(5).contains(r#""status":"invalid""#));
        assert!(check(1).contains(r#""raw_value":"0","unit":"unknown""#));
        fs::write(sensor.join("power1_input"), "0\n").unwrap();
        fs::write(sensor.join("power2_input"), "-410\n").unwrap();
        fs::write(sensor.join("power3_average"), "10000\n").unwrap();
        fs::write(sensor.join("power4_input"), "9223372036854775808\n").unwrap();
        symlink(sensor.join("power1_input"), sensor.join("power5_input")).unwrap();
        let power = |channel| report(&class, &devices, "hwmon0", channel, Reading::Power).unwrap();
        assert!(power(1).contains(r#""kind":"hwmon_power""#));
        assert!(power(1).contains(r#""raw_value":"0","unit":"microwatt""#));
        assert!(power(2).contains(r#""raw_value":"-410","unit":"microwatt""#));
        assert!(power(3).contains(r#""status":"unavailable""#));
        assert!(power(4).contains(r#""status":"invalid""#));
        assert!(power(5).contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }
}
