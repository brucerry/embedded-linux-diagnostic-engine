//! Inspect one explicitly selected Linux idle-state descriptor; never write its policy.
use crate::{
    cpu_topology::MAX_CPU,
    pcie_health::json_string,
    sysfs::{attribute_status, bounded_text, numeric_json},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

pub(crate) const MAX_STATE: u64 = 4095;

fn identity(dir: &Path) -> Result<(u64, u64), &'static str> {
    let row = fs::symlink_metadata(dir).map_err(attribute_status)?;
    if !row.is_dir() {
        return Err("invalid");
    }
    Ok((row.dev(), row.ino()))
}

fn field<T>(input: Result<T, &'static str>, encode: impl FnOnce(T) -> String) -> String {
    match input {
        Ok(value) => format!(r#"{{"status":"observed","value":{}}}"#, encode(value)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path, cpu: u64, index: u64) -> Result<String, String> {
    if cpu > MAX_CPU || index > MAX_STATE {
        return Err("CPU or idle-state index outside supported range".into());
    }
    let cpu_dir = root.join(format!("cpu{cpu}"));
    let idle = cpu_dir.join("cpuidle");
    let state = idle.join(format!("state{index}"));
    let current = || Ok::<_, &str>((identity(&cpu_dir)?, identity(&idle)?, identity(&state)?));
    let result = (|| {
        let initial = current()?;
        let label = field(
            bounded_text(&state.join("name")).and_then(|value| {
                if value.is_empty() || value.chars().any(char::is_control) {
                    Err("invalid")
                } else {
                    Ok(value)
                }
            }),
            |value| json_string(&value),
        );
        let latency = numeric_json(&state.join("latency"), false);
        let residency = numeric_json(&state.join("residency"), false);
        let disabled = field(
            bounded_text(&state.join("disable")).and_then(|value| match value.as_str() {
                "0" => Ok(false),
                "1" => Ok(true),
                _ => Err("invalid"),
            }),
            |value| value.to_string(),
        );
        if current().ok() != Some(initial) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","name":{label},"exit_latency_us":{latency},"target_residency_us":{residency},"disabled":{disabled}}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_idle_state","cpu":{cpu},"state_index":{index},"scope":"kernel_idle_state_descriptor","sample_relation":"separate_reads","runtime_residency_measured":false,"state_change":"none","result":{result}}}"#
    ))
}

pub(crate) fn run(cpu: u64, index: u64) -> Result<(), String> {
    println!(
        "{}",
        report(Path::new("/sys/devices/system/cpu"), cpu, index)?
    );
    Ok(())
}

fn accounting_report(root: &Path, cpu: u64, index: u64) -> Result<String, String> {
    if cpu > MAX_CPU || index > MAX_STATE {
        return Err("CPU or idle-state index outside supported range".into());
    }
    let cpu_dir = root.join(format!("cpu{cpu}"));
    let idle = cpu_dir.join("cpuidle");
    let state = idle.join(format!("state{index}"));
    let identity_chain =
        || Ok::<_, &str>((identity(&cpu_dir)?, identity(&idle)?, identity(&state)?));
    let result = (|| {
        let initial = identity_chain()?;
        let usage = numeric_json(&state.join("usage"), false);
        let time = numeric_json(&state.join("time"), false);
        let rejected = numeric_json(&state.join("rejected"), false);
        if identity_chain().ok() != Some(initial) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","usage":{usage},"kernel_accounted_time_us":{time},"rejected":{rejected}}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_idle_accounting","cpu":{cpu},"state_index":{index},"scope":"kernel_cpuidle_accounting","sample_relation":"separate_reads","hardware_residency_measured":false,"state_change":"none","result":{result}}}"#
    ))
}

pub(crate) fn run_accounting(cpu: u64, index: u64) -> Result<(), String> {
    println!(
        "{}",
        accounting_report(Path::new("/sys/devices/system/cpu"), cpu, index)?
    );
    Ok(())
}

fn idle_label(dir: &Path, name: &str) -> Result<String, &'static str> {
    bounded_text(&dir.join(name)).and_then(|value| {
        if value == "none" {
            Err("unavailable")
        } else if value.is_empty()
            || !value
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
        {
            Err("invalid")
        } else {
            Ok(value)
        }
    })
}

fn driver_report(root: &Path) -> String {
    let dir = root.join("cpuidle");
    let result = (|| {
        let baseline = identity(&dir)?;
        let driver = field(idle_label(&dir, "current_driver"), |v| json_string(&v));
        let mut attribute = "current_governor_ro";
        let mut governor = idle_label(&dir, attribute);
        if governor == Err("unavailable") {
            attribute = "current_governor";
            governor = idle_label(&dir, attribute);
        }
        let governor = field(governor, |v| json_string(&v));
        if identity(&dir).ok() != Some(baseline) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","driver":{driver},"governor":{governor},"governor_attribute":"{attribute}"}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_idle_driver","scope":"kernel_cpuidle_policy_labels","sample_relation":"separate_reads","runtime_residency_measured":false,"state_change":"none","result":{result}}}"#
    )
}

pub(crate) fn run_driver() {
    println!("{}", driver_report(Path::new("/sys/devices/system/cpu")));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn accounting_preserves_missing_zero_and_invalid_counters() {
        let root = std::env::temp_dir().join(format!("eld-idle-accounting-{}", std::process::id()));
        let state = root.join("cpu0/cpuidle/state2");
        fs::create_dir_all(&state).unwrap();
        fs::write(state.join("usage"), "0\n").unwrap();
        fs::write(state.join("time"), "18446744073709551615\n").unwrap();
        let text = accounting_report(&root, 0, 2).unwrap();
        assert!(text.contains(r#""usage":{"status":"observed","value":"0"}"#));
        assert!(text.contains(
            r#""kernel_accounted_time_us":{"status":"observed","value":"18446744073709551615"}"#
        ));
        assert!(text.contains(r#""rejected":{"status":"unavailable"}"#));
        assert!(text.contains(r#""hardware_residency_measured":false"#));
        fs::write(state.join("time"), "18446744073709551616\n").unwrap();
        fs::write(state.join("rejected"), "-1\n").unwrap();
        fs::remove_file(state.join("usage")).unwrap();
        symlink(state.join("time"), state.join("usage")).unwrap();
        let bad = accounting_report(&root, 0, 2).unwrap();
        for field in ["usage", "kernel_accounted_time_us", "rejected"] {
            assert!(bad.contains(&format!(r#""{field}":{{"status":"invalid"}}"#)));
        }
        assert!(accounting_report(&root, MAX_CPU + 1, 2).is_err());
        assert!(accounting_report(&root, 0, MAX_STATE + 1).is_err());
        assert!(accounting_report(&root, 0, 3)
            .unwrap()
            .contains(r#""result":{"status":"unavailable"}"#));
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn driver_and_governor_are_optional_read_only_labels() {
        let root = std::env::temp_dir().join(format!("eld-cpu-idle-driver-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        assert!(driver_report(&root).contains(r#""result":{"status":"unavailable"}"#));
        let dir = root.join("cpuidle");
        fs::create_dir(&dir).unwrap();
        fs::write(dir.join("current_driver"), "intel_idle\n").unwrap();
        fs::write(dir.join("current_governor"), "menu\n").unwrap();
        let alternate = driver_report(&root);
        assert!(alternate.contains(r#""governor_attribute":"current_governor""#));
        assert!(alternate.contains(r#""driver":{"status":"observed","value":"intel_idle"}"#));
        assert!(alternate.contains(r#""governor":{"status":"observed","value":"menu"}"#));
        fs::write(dir.join("current_governor_ro"), "teo\n").unwrap();
        let preferred = driver_report(&root);
        assert!(preferred.contains(r#""governor_attribute":"current_governor_ro""#));
        assert!(preferred.contains(r#""governor":{"status":"observed","value":"teo"}"#));
        fs::write(dir.join("current_governor_ro"), "bad label\n").unwrap();
        assert!(driver_report(&root).contains(r#""governor":{"status":"invalid"}"#));
        assert_eq!(fs::read(dir.join("current_governor")).unwrap(), b"menu\n");
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn distinguishes_zero_disabled_missing_and_malformed_without_writes() {
        let root = std::env::temp_dir().join(format!("eld-cpu-idle-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let state = root.join("cpu0/cpuidle/state2");
        fs::create_dir_all(&state).unwrap();
        fs::write(state.join("name"), "C2\n").unwrap();
        fs::write(state.join("latency"), "0\n").unwrap();
        fs::write(state.join("disable"), "1\n").unwrap();
        let text = report(&root, 0, 2).unwrap();
        assert!(text.contains(r#""exit_latency_us":{"status":"observed","value":"0"}"#));
        assert!(text.contains(r#""target_residency_us":{"status":"unavailable"}"#));
        assert!(text.contains(r#""disabled":{"status":"observed","value":true}"#));
        assert_eq!(fs::read(state.join("disable")).unwrap(), b"1\n");
        fs::write(state.join("disable"), "2\n").unwrap();
        assert!(report(&root, 0, 2)
            .unwrap()
            .contains(r#""disabled":{"status":"invalid"}"#));
        assert!(report(&root, 0, 1)
            .unwrap()
            .contains(r#""result":{"status":"unavailable"}"#));
        symlink(&state, state.with_file_name("state3")).unwrap();
        assert!(report(&root, 0, 3)
            .unwrap()
            .contains(r#""result":{"status":"invalid"}"#));
        assert!(report(&root, 0, MAX_STATE + 1).is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
