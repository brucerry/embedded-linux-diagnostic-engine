//! Report kernel runtime-PM state and accounting for one selected PCI function.
use crate::pcie::bdf;
use crate::pcie_health::json_string;
use crate::sysfs::{attribute_status, bounded_text};
use std::{
    fs::{self, File},
    os::unix::{fs::MetadataExt, io::AsRawFd},
    path::{Path, PathBuf},
    thread,
    time::{Duration, Instant},
};

fn directory_identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let st = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !st.is_dir() {
        return Err("invalid");
    }
    Ok((st.dev(), st.ino()))
}

type Identity = (u64, u64);
type RegistrationIdentity = (PathBuf, Identity, Identity);

fn registration_identity(
    registration: &Path,
    devices: &Path,
    id: &str,
) -> Result<RegistrationIdentity, &'static str> {
    let target = fs::canonicalize(registration).map_err(attribute_status)?;
    if !target.starts_with(devices) || target.file_name().and_then(|name| name.to_str()) != Some(id)
    {
        return Err("invalid");
    }
    let pci = directory_identity(&target)?;
    let power = directory_identity(&target.join("power"))?;
    Ok((target, pci, power))
}

fn open_pinned_dir(path: &Path, expected: Identity) -> Result<File, &'static str> {
    let file = File::open(path).map_err(attribute_status)?;
    let meta = file.metadata().map_err(attribute_status)?;
    if !meta.is_dir() || (meta.dev(), meta.ino()) != expected {
        return Err("changed");
    }
    Ok(file)
}

// Linux exposes the open directory through procfs; retain both descriptors so
// neither directory inode can be recycled while this observation is in flight.
struct Registration {
    identity: RegistrationIdentity,
    _pci: File,
    power: File,
}

impl Registration {
    fn open(registration: &Path, devices: &Path, id: &str) -> Result<Self, &'static str> {
        let identity = registration_identity(registration, devices, id)?;
        let pci = open_pinned_dir(&identity.0, identity.1)?;
        let power = open_pinned_dir(&identity.0.join("power"), identity.2)?;
        let handle = Self {
            identity,
            _pci: pci,
            power,
        };
        if !handle.matches(registration, devices, id) {
            return Err("changed");
        }
        Ok(handle)
    }

    fn matches(&self, registration: &Path, devices: &Path, id: &str) -> bool {
        registration_identity(registration, devices, id).as_ref() == Ok(&self.identity)
    }

    fn power_path(&self) -> PathBuf {
        Path::new("/proc/self/fd").join(self.power.as_raw_fd().to_string())
    }
}

fn state(raw: &str) -> Result<String, &'static str> {
    match raw {
        "active" | "suspended" | "suspending" | "resuming" | "unsupported" | "error" => {
            Ok(json_string(raw))
        }
        _ => Err("invalid"),
    }
}

fn counter(raw: &str) -> Result<u64, &'static str> {
    let value = raw.parse::<u64>().map_err(|_| "invalid")?;
    if raw == value.to_string() {
        Ok(value)
    } else {
        Err("invalid")
    }
}

fn milliseconds(raw: &str) -> Result<String, &'static str> {
    // Keep the whole kernel u64 value through JS/JSON readers.
    counter(raw).map(|_| json_string(raw))
}

pub(crate) const MAX_SAMPLE_MS: u64 = 2_000;

fn boot_identity(path: &Path) -> Result<String, &'static str> {
    let id = bounded_text(path)?;
    if id.len() == 36
        && id.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        })
        && id.bytes().any(|b| !matches!(b, b'0' | b'-'))
    {
        Ok(id.to_ascii_lowercase())
    } else {
        Err("invalid")
    }
}

fn counter_delta(before: Result<u64, &'static str>, after: Result<u64, &'static str>) -> String {
    let reason = match (before, after) {
        (Ok(a), Ok(b)) if b >= a => {
            return format!(r#"{{"status":"observed","value":"{}"}}"#, b - a);
        }
        (Ok(_), Ok(_)) => "counter_decreased",
        _ => "sample_not_observed",
    };
    format!(r#"{{"status":"not_comparable","reason":"{reason}"}}"#)
}

fn report_window(
    index: &Path,
    devices: &Path,
    boot: &Path,
    selected: &str,
    wait_ms: u64,
    wait: impl FnOnce(Duration),
) -> Result<String, String> {
    if !(1..=MAX_SAMPLE_MS).contains(&wait_ms) {
        return Err(format!(
            "sample delay must be 1..={MAX_SAMPLE_MS} milliseconds"
        ));
    }
    let id = bdf(selected)?;
    let device = json_string(&id);
    let withheld = |status, reason| {
        format!(
            r#"{{"schema_version":1,"kind":"pcie_runtime_pm_window","device":{device},"status":"{status}","reason":"{reason}"}}"#
        )
    };
    let registration = index.join(&id);
    let before_boot = match boot_identity(boot) {
        Ok(value) => value,
        Err(_) => return Ok(withheld("not_comparable", "boot_identity_unavailable")),
    };
    let handle = match Registration::open(&registration, devices, &id) {
        Ok(value) => value,
        Err(status) => return Ok(withheld(status, "registration_unavailable")),
    };
    let power = handle.power_path();
    let sample = || {
        (
            bounded_text(&power.join("runtime_active_time")).and_then(|raw| counter(&raw)),
            bounded_text(&power.join("runtime_suspended_time")).and_then(|raw| counter(&raw)),
        )
    };
    let start = Instant::now();
    let (active_before, suspended_before) = sample();
    if !handle.matches(&registration, devices, &id) {
        return Ok(withheld("changed", "registration_changed"));
    }
    wait(Duration::from_millis(wait_ms));
    if !handle.matches(&registration, devices, &id) {
        return Ok(withheld("changed", "registration_changed"));
    }
    let (active_after, suspended_after) = sample();
    if !handle.matches(&registration, devices, &id) {
        return Ok(withheld("changed", "registration_changed"));
    }
    if boot_identity(boot).as_ref() != Ok(&before_boot) {
        return Ok(withheld(
            "not_comparable",
            "boot_identity_changed_or_unavailable",
        ));
    }
    let elapsed = start.elapsed().as_millis();
    if elapsed < u128::from(wait_ms) || elapsed > u128::from(wait_ms + 500) {
        return Ok(withheld("not_comparable", "sample_interval_out_of_bounds"));
    }
    let active = counter_delta(active_before, active_after);
    let suspended = counter_delta(suspended_before, suspended_after);
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pcie_runtime_pm_window","device":{device},"status":"observed","sample_relation":"separate_reads","registration":"same_pinned_registration","requested_wait_ms":{wait_ms},"elapsed_ms":{elapsed},"counter_unit":"milliseconds","runtime_active_delta":{active},"runtime_suspended_delta":{suspended}}}"#
    ))
}

pub(crate) fn run_window(selected: &str, wait_ms: u64) -> Result<(), String> {
    println!(
        "{}",
        report_window(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            Path::new("/proc/sys/kernel/random/boot_id"),
            selected,
            wait_ms,
            thread::sleep,
        )?
    );
    Ok(())
}

fn report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let registration = index.join(&id);
    let device = json_string(&id);
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"kind":"pcie_runtime_pm","device":{device},"status":"{status}"}}"#
        )
    };
    let handle = match Registration::open(&registration, devices, &id) {
        Ok(value) => value,
        Err(status) => return Ok(withheld(status)),
    };
    let power = handle.power_path();
    let field = |name: &str, decode: fn(&str) -> Result<String, &'static str>| match bounded_text(
        &power.join(name),
    )
    .and_then(|raw| decode(&raw))
    {
        Ok(value) => format!(r#"{{"status":"observed","value":{value}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    let runtime = field("runtime_status", state);
    let active = field("runtime_active_time", milliseconds);
    let suspended = field("runtime_suspended_time", milliseconds);
    if !handle.matches(&registration, devices, &id) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pcie_runtime_pm","device":{device},"status":"observed","sample_relation":"separate_reads","counter_unit":"milliseconds","runtime_status":{runtime},"runtime_active_time":{active},"runtime_suspended_time":{suspended}}}"#
    ))
}

pub(crate) fn run(selected: &str) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            selected
        )?
    );
    Ok(())
}

enum PciRootField {
    PowerState,
    D3coldPolicy,
}

impl PciRootField {
    fn attribute(&self) -> &'static str {
        match self {
            Self::PowerState => "power_state",
            Self::D3coldPolicy => "d3cold_allowed",
        }
    }
}

fn read_pinned_pci_field(
    index: &Path,
    devices: &Path,
    id: &str,
    field: PciRootField,
) -> Result<String, &'static str> {
    let registration = index.join(id);
    let handle = Registration::open(&registration, devices, id)?;
    let pinned = Path::new("/proc/self/fd").join(handle._pci.as_raw_fd().to_string());
    let value = bounded_text(&pinned.join(field.attribute()));
    if !handle.matches(&registration, devices, id) {
        Err("changed")
    } else {
        value
    }
}

fn power_state_report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let value =
        read_pinned_pci_field(index, devices, &id, PciRootField::PowerState).and_then(|raw| {
            match raw.as_str() {
                "D0" | "D1" | "D2" | "D3hot" | "D3cold" | "unknown" | "error" => Ok(raw),
                _ => Err("invalid"),
            }
        });
    let state = match value {
        Ok(value) => format!(r#"{{"status":"observed","value":{}}}"#, json_string(&value)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pci_power_state","device":{},"scope":"kernel_reported_d_state_only","power_state":{state},"power_draw":"not_assessed","state_change":"none"}}"#,
        json_string(&id)
    ))
}

pub(crate) fn run_power_state(selected: &str) -> Result<(), String> {
    println!(
        "{}",
        power_state_report(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            selected
        )?
    );
    Ok(())
}

fn d3cold_report(index: &Path, devices: &Path, selected: &str) -> Result<String, String> {
    let id = bdf(selected)?;
    let value =
        read_pinned_pci_field(index, devices, &id, PciRootField::D3coldPolicy).and_then(|raw| {
            match raw.as_str() {
                "0" => Ok(false),
                "1" => Ok(true),
                _ => Err("invalid"),
            }
        });
    let policy = match value {
        Ok(allowed) => format!(r#"{{"status":"observed","allowed":{allowed}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    Ok(format!(
        r#"{{"schema_version":1,"kind":"pci_d3cold_policy","device":{},"scope":"kernel_policy_bit_only","policy":{policy},"power_state":"not_assessed","power_draw":"not_assessed","state_change":"none"}}"#,
        json_string(&id)
    ))
}

pub(crate) fn run_d3cold_policy(selected: &str) -> Result<(), String> {
    println!(
        "{}",
        d3cold_report(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            selected,
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn d3cold_policy_preserves_false_and_never_claims_a_power_state() {
        let root = std::env::temp_dir().join(format!("eld-pci-d3cold-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let field = pci.join("d3cold_allowed");
        fs::create_dir_all(pci.join("power")).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        let snapshot = || d3cold_report(&index, &devices, id).unwrap();
        assert!(snapshot().contains(r#""policy":{"status":"unavailable"}"#));
        for (raw, allowed) in [("0", false), ("1", true)] {
            fs::write(&field, format!("{raw}\n")).unwrap();
            let row = snapshot();
            assert!(row.contains(&format!(
                r#""policy":{{"status":"observed","allowed":{allowed}}}"#
            )));
            assert!(row.contains(r#""power_state":"not_assessed""#));
        }
        for raw in ["2", "true", "00"] {
            fs::write(&field, raw).unwrap();
            assert!(snapshot().contains(r#""policy":{"status":"invalid"}"#));
        }
        assert!(d3cold_report(&index, &devices, "../device").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn power_state_distinguishes_kernel_labels_and_absent_data() {
        let root = std::env::temp_dir().join(format!("eld-pci-power-state-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let field = pci.join("power_state");
        fs::create_dir_all(pci.join("power")).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        let snapshot = || power_state_report(&index, &devices, id).unwrap();
        assert!(snapshot().contains(r#""power_state":{"status":"unavailable"}"#));
        for value in ["D0", "D1", "D2", "D3hot", "D3cold", "unknown", "error"] {
            fs::write(&field, format!("{value}\n")).unwrap();
            assert!(snapshot().contains(&format!(
                r#""power_state":{{"status":"observed","value":"{value}"}}"#
            )));
        }
        fs::write(&field, "active\n").unwrap();
        assert!(snapshot().contains(r#""power_state":{"status":"invalid"}"#));
        assert!(power_state_report(&index, &devices, "../device").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn runtime_pm_keeps_kernel_states_zero_and_missing_separate() {
        let root = std::env::temp_dir().join(format!("eld-pci-rpm-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        fs::write(power.join("runtime_status"), "suspending\n").unwrap();
        fs::write(power.join("runtime_active_time"), "0\n").unwrap();
        let snapshot = report(&index, &devices, id).unwrap();
        assert!(snapshot.contains(r#""runtime_status":{"status":"observed","value":"suspending"}"#));
        assert!(snapshot.contains(r#""runtime_active_time":{"status":"observed","value":"0"}"#));
        assert!(snapshot.contains(r#""runtime_suspended_time":{"status":"unavailable"}"#));
        fs::rename(&power, pci.join("indirect")).unwrap();
        symlink(pci.join("indirect"), &power).unwrap();
        let refused = report(&index, &devices, id).unwrap();
        assert!(refused.ends_with(r#""status":"invalid"}"#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn pinned_directory_does_not_follow_replacement_at_fixed_bdf() {
        let root = std::env::temp_dir().join(format!("eld-pci-rpm-pin-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        let registration = index.join(id);
        symlink(&pci, &registration).unwrap();
        fs::write(power.join("runtime_active_time"), "17\n").unwrap();
        let pin = Registration::open(&registration, &devices, id).unwrap();
        assert!(pin.matches(&registration, &devices, id));
        fs::rename(&power, pci.join("former-power")).unwrap();
        fs::create_dir(&power).unwrap();
        fs::write(power.join("runtime_active_time"), "91\n").unwrap();
        assert!(!pin.matches(&registration, &devices, id));
        assert_eq!(
            bounded_text(&pin.power_path().join("runtime_active_time")).unwrap(),
            "17"
        );
        assert_eq!(
            bounded_text(&power.join("runtime_active_time")).unwrap(),
            "91"
        );
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn version_one_snapshots_cannot_prove_registration_continuity() {
        let root =
            std::env::temp_dir().join(format!("eld-pci-rpm-continuity-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        let write_sample = || {
            fs::write(power.join("runtime_status"), "active\n").unwrap();
            fs::write(power.join("runtime_active_time"), "5\n").unwrap();
            fs::write(power.join("runtime_suspended_time"), "0\n").unwrap();
        };
        write_sample();
        let first = report(&index, &devices, id).unwrap();
        let old_identity = (directory_identity(&pci), directory_identity(&power));
        // Retain the old registration so its inodes cannot be recycled.
        fs::rename(&pci, devices.join("former-registration")).unwrap();
        fs::create_dir_all(&power).unwrap();
        write_sample();
        assert_ne!(old_identity.0, directory_identity(&pci));
        assert_ne!(old_identity.1, directory_identity(&power));
        assert_eq!(first, report(&index, &devices, id).unwrap());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn window_refuses_changed_identity_or_boot_and_preserves_counter_semantics() {
        let root = std::env::temp_dir().join(format!("eld-pci-rpm-window-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let id = "0000:01:00.0";
        let pci = devices.join(id);
        let power = pci.join("power");
        let boot = root.join("boot");
        let boot_a = "52a4899d-d181-4201-9e70-c2f755a3108d";
        fs::create_dir_all(&power).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&pci, index.join(id)).unwrap();
        fs::write(&boot, boot_a).unwrap();
        fs::write(power.join("runtime_active_time"), "9").unwrap();
        fs::write(power.join("runtime_suspended_time"), "0").unwrap();
        let stable = report_window(&index, &devices, &boot, id, 2, |delay| {
            fs::write(power.join("runtime_active_time"), "13").unwrap();
            thread::sleep(delay);
        })
        .unwrap();
        assert!(stable.contains(r#""runtime_active_delta":{"status":"observed","value":"4"}"#));
        assert!(stable.contains(r#""runtime_suspended_delta":{"status":"observed","value":"0"}"#));
        assert!(!stable.contains(boot_a));
        let decrease = report_window(&index, &devices, &boot, id, 2, |delay| {
            fs::write(power.join("runtime_active_time"), "12").unwrap();
            fs::remove_file(power.join("runtime_suspended_time")).unwrap();
            thread::sleep(delay);
        })
        .unwrap();
        assert!(decrease.contains(
            r#""runtime_active_delta":{"status":"not_comparable","reason":"counter_decreased"}"#
        ));
        assert!(decrease.contains(r#""runtime_suspended_delta":{"status":"not_comparable","reason":"sample_not_observed"}"#));
        let reboot = report_window(&index, &devices, &boot, id, 2, |delay| {
            fs::write(&boot, "52a4899d-d181-4201-9e70-c2f755a3108e").unwrap();
            thread::sleep(delay);
        })
        .unwrap();
        assert!(reboot.contains(r#""reason":"boot_identity_changed_or_unavailable""#));
        assert!(!reboot.contains("runtime_active_delta"));
        let changed = report_window(&index, &devices, &boot, id, 2, |delay| {
            fs::rename(&power, pci.join("old-power")).unwrap();
            fs::create_dir(&power).unwrap();
            thread::sleep(delay);
        })
        .unwrap();
        assert!(changed.contains(r#""reason":"registration_changed""#));
        assert!(!changed.contains("runtime_active_delta"));
        assert!(
            report_window(&index, &devices, &boot, id, MAX_SAMPLE_MS + 1, |_| panic!(
                "invalid delay waited"
            ))
            .is_err()
        );
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn runtime_pm_rejects_unexpected_text_and_preserves_u64() {
        assert!(state("runtime unknown").is_err());
        assert_eq!(state("unsupported").unwrap(), r#""unsupported""#);
        for value in ["+1", "000", "-1", "18446744073709551616"] {
            assert!(milliseconds(value).is_err());
        }
        assert_eq!(
            milliseconds("18446744073709551615").unwrap(),
            r#""18446744073709551615""#
        );
    }
}
