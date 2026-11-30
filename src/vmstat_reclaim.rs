//! Read selected system-wide Linux VM event counters without inducing pressure.
use crate::sysfs::{attribute_status, name_digits, open_attribute};
use std::io::Read;
use std::path::Path;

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
    let mut raw = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(MAX_BYTES as u64 + 1)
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
}
