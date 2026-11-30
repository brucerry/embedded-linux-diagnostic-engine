//! Read selected system-wide Linux VM event counters without inducing pressure.
use crate::sysfs::{attribute_status, bounded_text, name_digits, open_attribute};
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;
use std::time::{Duration, Instant};

pub(crate) const MAX_WAIT_MS: u64 = 2000;
const MAX_BYTES: usize = 64 * 1024;
const COUNTERS: [(&str, &str); 6] = [
    ("pswpin", "pages"),
    ("pswpout", "pages"),
    ("pgmajfault", "events"),
    ("pgscan_kswapd", "pages"),
    ("pgscan_direct", "pages"),
    ("oom_kill", "events"),
];

fn counter(raw: &str, key: &str) -> Result<u64, &'static str> {
    let mut found = None;
    for line in raw.lines() {
        let mut fields = line.split_ascii_whitespace();
        if fields.next() != Some(key) {
            continue;
        }
        if found.is_some() {
            return Err("invalid");
        }
        let value = fields.next().ok_or("invalid")?;
        if fields.next().is_some() || !name_digits(value) {
            return Err("invalid");
        }
        found = Some(value.parse::<u64>().map_err(|_| "invalid")?);
    }
    found.ok_or("unavailable")
}

fn read_snapshot(path: &Path) -> Result<String, &'static str> {
    let mut file = open_attribute(path).map_err(attribute_status)?;
    read_counters(&mut file)
}

fn read_counters(file: &mut File) -> Result<String, &'static str> {
    let mut raw = String::new();
    file.take(MAX_BYTES as u64 + 1)
        .read_to_string(&mut raw)
        .map_err(attribute_status)?;
    if raw.len() > MAX_BYTES || raw.trim().is_empty() || !raw.ends_with('\n') {
        return Err("invalid");
    }
    Ok(raw)
}

fn report(raw: Result<&str, &'static str>) -> String {
    let counters = COUNTERS
        .iter()
        .map(|(key, unit)| {
            let value = match raw.and_then(|s| counter(s, key)) {
                Ok(value) => format!(r#"{{"status":"observed","value":"{value}"}}"#),
                Err(status) => format!(r#"{{"status":"{status}"}}"#),
            };
            format!(r#""{key}":{{"unit":"{unit}","observation":{value}}}"#)
        })
        .collect::<Vec<_>>()
        .join(",");
    format!(
        r#"{{"schema_version":1,"kind":"linux_vmstat_reclaim","scope":"system_wide_vm_event_counters","sampled_rate":false,"counters":{{{counters}}}}}"#
    )
}

pub(crate) fn run() {
    println!(
        "{}",
        report(
            read_snapshot(Path::new("/proc/vmstat"))
                .as_deref()
                .map_err(|&e| e)
        )
    );
}

fn boot_identity(path: &Path) -> Option<String> {
    let id = bounded_text(path).ok()?;
    (id.len() == 36
        && id.bytes().any(|b| b != b'-' && b != b'0')
        && id.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        }))
    .then_some(id)
}

fn field_window(before: &str, after: &str, key: &str) -> String {
    match (counter(before, key), counter(after, key)) {
        (Ok(a), Ok(b)) => match b.checked_sub(a) {
            Some(delta) => {
                format!(r#"{{"status":"observed","before":"{a}","after":"{b}","delta":"{delta}"}}"#)
            }
            None => format!(r#"{{"status":"decreased_or_reset","before":"{a}","after":"{b}"}}"#),
        },
        (a, b) => {
            let sa = a.err().unwrap_or("observed");
            let sb = b.err().unwrap_or("observed");
            format!(r#"{{"status":"not_comparable","before_status":"{sa}","after_status":"{sb}"}}"#)
        }
    }
}

fn window(raw: &Path, boot: &Path, wait_ms: u64, pause: impl FnOnce()) -> String {
    let base = format!(
        r#""schema_version":1,"kind":"linux_vmstat_window","scope":"system_wide_vm_event_counters","requested_wait_ms":{wait_ms},"sampled_rate":false"#
    );
    let refuse = |reason| format!(r#"{{{base},"status":"not_comparable","reason":"{reason}"}}"#);
    let sample = || -> Result<(String, String, u128), &'static str> {
        let initial = boot_identity(boot).ok_or("boot_identity_unavailable")?;
        let mut file = open_attribute(raw).map_err(attribute_status)?;
        let start = Instant::now();
        let first = read_counters(&mut file)?;
        if boot_identity(boot).as_ref() != Some(&initial) {
            return Err("boot_identity_changed_or_unavailable");
        }
        pause();
        if boot_identity(boot).as_ref() != Some(&initial) {
            return Err("boot_identity_changed_or_unavailable");
        }
        file.seek(SeekFrom::Start(0)).map_err(attribute_status)?;
        let interval = start.elapsed().as_millis();
        if interval < u128::from(wait_ms) {
            return Err("monotonic_interval_unverified");
        }
        let second = read_counters(&mut file)?;
        if boot_identity(boot).as_ref() != Some(&initial) {
            return Err("boot_identity_changed_or_unavailable");
        }
        Ok((first, second, interval))
    };
    let (first, second, interval) = match sample() {
        Ok(value) => value,
        Err(reason) => return refuse(reason),
    };
    let counters = COUNTERS
        .iter()
        .map(|(key, unit)| {
            let result = field_window(&first, &second, key);
            format!(r#""{key}":{{"unit":"{unit}","result":{result}}}"#)
        })
        .collect::<Vec<_>>()
        .join(",");
    format!(
        r#"{{{base},"status":"observed","continuity":"same_open_proc_file_and_boot","sample_start_interval_ms":{interval},"counters":{{{counters}}}}}"#
    )
}

pub(crate) fn run_window(wait_ms: u64) -> Result<(), String> {
    if !(1..=MAX_WAIT_MS).contains(&wait_ms) {
        return Err(format!(
            "VM counter window requires --sample-ms in 1..={MAX_WAIT_MS}"
        ));
    }
    println!(
        "{}",
        window(
            Path::new("/proc/vmstat"),
            Path::new("/proc/sys/kernel/random/boot_id"),
            wait_ms,
            || std::thread::sleep(Duration::from_millis(wait_ms)),
        )
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reports_wide_observed_and_absent_counters_separately() {
        let json = report(Ok("pgmajfault 18446744073709551615\npgscan_direct 0\n"));
        assert!(json.contains(r#""value":"18446744073709551615""#));
        assert!(json.contains(
            r#""pgscan_direct":{"unit":"pages","observation":{"status":"observed","value":"0"}}"#
        ));
        assert!(
            json.contains(r#""pswpout":{"unit":"pages","observation":{"status":"unavailable"}}"#)
        );
    }

    #[test]
    fn exact_keys_and_independent_invalid_observations() {
        assert_eq!(
            counter("pgscan_direct_normal 17\n", "pgscan_direct"),
            Err("unavailable")
        );
        for bad in [
            "pswpin\n",
            "pswpin -1\n",
            "pswpin 0 2\n",
            "pswpin 0\npswpin 0\n",
            "pswpin 18446744073709551616\n",
        ] {
            assert_eq!(counter(bad, "pswpin"), Err("invalid"));
        }
        assert_eq!(counter("pswpin +1\npswpout 2\n", "pswpout"), Ok(2));
    }
    #[test]
    fn file_parser_refuses_truncated_and_oversized_snapshots() {
        let path = std::env::temp_dir().join(format!("eld-vmstat-test-{}", std::process::id()));
        use std::{fs, io::Write};
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .unwrap();
        file.write_all(b"pswpin 0").unwrap();
        assert_eq!(read_snapshot(&path), Err("invalid"));
        file.write_all(b"\n").unwrap();
        assert_eq!(read_snapshot(&path), Ok("pswpin 0\n".into()));
        file.write_all(&vec![b' '; MAX_BYTES]).unwrap();
        assert_eq!(read_snapshot(&path), Err("invalid"));
        fs::remove_file(path).unwrap();
    }
    #[test]
    fn window_does_not_wrap_decreased_or_absent_counters_into_a_delta() {
        assert_eq!(
            field_window("pswpin 4\n", "pswpin 2\n", "pswpin"),
            r#"{"status":"decreased_or_reset","before":"4","after":"2"}"#
        );
        assert_eq!(
            field_window("pswpin 4\n", "pswpin 4\n", "pswpin"),
            r#"{"status":"observed","before":"4","after":"4","delta":"0"}"#
        );
        assert_eq!(
            field_window("pswpin 1\n", "pswpin -1\n", "pswpin"),
            r#"{"status":"not_comparable","before_status":"observed","after_status":"invalid"}"#
        );
    }

    #[test]
    fn boot_change_refuses_to_print_numeric_evidence() {
        use std::fs;
        let root = std::env::temp_dir().join(format!("eld-vmstat-window-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let counts = root.join("vmstat");
        let boot = root.join("boot_id");
        fs::write(&counts, "pswpin 42\n").unwrap();
        fs::write(&boot, "23026246-b724-45dc-a50b-dfe4958d0fb8\n").unwrap();
        let report = window(&counts, &boot, 1, || {
            fs::write(&boot, "55404c79-1b0b-4b7e-8595-cb9bae67a7aa\n").unwrap();
        });
        assert!(report.contains("boot_identity_changed_or_unavailable"));
        assert!(!report.contains(r#""counters":"#));
        assert!(!report.contains("23026246"));
        fs::remove_dir_all(root).unwrap();
    }
}
