//! Read one selected cpufreq policy without setting a governor or frequency.
use crate::sysfs::{attribute_status, bounded_text, name_digits, numeric_json, open_attribute};
use std::{collections::BTreeMap, fs, io::Read, os::unix::fs::MetadataExt, path::Path};

fn validate(policy: &str) -> Result<(), String> {
    let Some(index) = policy.strip_prefix("policy") else {
        return Err("expected a canonical policyN selector".into());
    };
    if index.is_empty()
        || index.len() > 7
        || (index.len() > 1 && index.starts_with('0'))
        || !index.bytes().all(|b| b.is_ascii_digit())
    {
        return Err("expected a canonical policyN selector".into());
    }
    Ok(())
}

fn identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let m = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !m.is_dir() {
        return Err("invalid");
    }
    Ok((m.dev(), m.ino()))
}

fn report(root: &Path, policy: &str) -> Result<String, String> {
    validate(policy)?;
    let selected = root.join(policy);
    let identity = || identity(&selected);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"cpufreq_policy","policy":"{policy}","status":"{state}"}}"#
        )
    };
    let initial = match identity() {
        Ok(id) => id,
        Err(state) => return Ok(withheld(state)),
    };
    let items = [
        "scaling_min_freq",
        "scaling_max_freq",
        "scaling_cur_freq",
        "cpuinfo_cur_freq",
    ];
    let fields = items
        .iter()
        .map(|key| {
            let reading = bounded_text(&selected.join(key)).and_then(|raw| {
                if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
                    return Err("invalid");
                }
                raw.parse::<u64>().ok().filter(|n| *n > 0).ok_or("invalid")
            });
            let value = match reading {
                Ok(n) => format!(r#"{{"status":"observed","value":"{n}"}}"#),
                Err(status) => format!(r#"{{"status":"{status}"}}"#),
            };
            format!(r#""{key}":{value}"#)
        })
        .collect::<Vec<_>>()
        .join(",");
    if identity().ok() != Some(initial) {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"cpufreq_policy","policy":"{policy}","status":"observed","unit":"kHz","fields":{{{fields}}}}}"#
    ))
}

pub(crate) fn run(policy: &str) -> Result<(), String> {
    println!(
        "{}",
        report(Path::new("/sys/devices/system/cpu/cpufreq"), policy)?
    );
    Ok(())
}

const MAX_STATS_BYTES: u64 = 4096;
const MAX_FREQUENCIES: usize = 128;

fn parse_residency(raw: &str) -> Result<BTreeMap<u64, u64>, &'static str> {
    if raw.len() as u64 > MAX_STATS_BYTES || !raw.ends_with('\n') {
        return Err("invalid");
    }
    let mut rows = BTreeMap::new();
    for line in raw.lines() {
        let mut cells = line.split_ascii_whitespace();
        let mut number = || {
            cells
                .next()
                .filter(|c| name_digits(c))
                .and_then(|c| c.parse::<u64>().ok())
                .ok_or("invalid")
        };
        let khz = number()?;
        let ticks = number()?;
        if cells.next().is_some()
            || khz == 0
            || rows.len() == MAX_FREQUENCIES
            || rows.insert(khz, ticks).is_some()
        {
            return Err("invalid");
        }
    }
    if rows.is_empty() {
        Err("invalid")
    } else {
        Ok(rows)
    }
}

fn read_residency(path: &Path) -> Result<BTreeMap<u64, u64>, &'static str> {
    let mut raw = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take(MAX_STATS_BYTES + 1)
        .read_to_string(&mut raw)
        .map_err(attribute_status)?;
    parse_residency(&raw)
}

fn stats_report(root: &Path, policy: &str) -> Result<String, String> {
    validate(policy)?;
    let selected = root.join(policy);
    let stats = selected.join("stats");
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"kind":"cpufreq_stats","policy":"{policy}","status":"{status}"}}"#
        )
    };
    let initial_policy = match identity(&selected) {
        Ok(id) => id,
        Err(status) => return Ok(withheld(status)),
    };
    let initial_stats = match identity(&stats) {
        Ok(id) => id,
        Err(status) => return Ok(withheld(status)),
    };
    let transitions = numeric_json(&stats.join("total_trans"), false);
    let residency = match read_residency(&stats.join("time_in_state")) {
        Ok(rows) => {
            let values = rows
                .iter()
                .map(|(frequency, time)| {
                    format!(r#"{{"frequency_khz":"{frequency}","user_time_ticks":"{time}"}}"#)
                })
                .collect::<Vec<_>>()
                .join(",");
            format!(r#"{{"status":"observed","rows":[{values}]}}"#)
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    if identity(&stats).ok() != Some(initial_stats)
        || identity(&selected).ok() != Some(initial_policy)
    {
        return Ok(withheld("changed"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"cpufreq_stats","policy":"{policy}","status":"observed","sample_relation":"separate_reads","continuity":"not_assessed","total_transitions":{transitions},"time_in_state":{residency}}}"#
    ))
}

pub(crate) fn run_stats(policy: &str) -> Result<(), String> {
    println!(
        "{}",
        stats_report(Path::new("/sys/devices/system/cpu/cpufreq"), policy)?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn keeps_scaling_and_hardware_observations_separate() {
        let root =
            std::env::temp_dir().join(format!("eld-selected-cpufreq-{}", std::process::id()));
        let policy = root.join("policy0");
        fs::create_dir_all(&policy).unwrap();
        fs::write(policy.join("scaling_min_freq"), "400000\n").unwrap();
        fs::write(policy.join("scaling_max_freq"), "2500000\n").unwrap();
        fs::write(policy.join("scaling_cur_freq"), "1200000\n").unwrap();
        let out = report(&root, "policy0").unwrap();
        assert!(out.contains(r#""unit":"kHz""#));
        assert!(out.contains(r#""scaling_cur_freq":{"status":"observed","value":"1200000"}"#));
        assert!(out.contains(r#""cpuinfo_cur_freq":{"status":"unavailable"}"#));
        symlink(
            policy.join("scaling_cur_freq"),
            policy.join("cpuinfo_cur_freq"),
        )
        .unwrap();
        assert!(report(&root, "policy0")
            .unwrap()
            .contains(r#""cpuinfo_cur_freq":{"status":"invalid"}"#));
        assert!(report(&root, "policy1")
            .unwrap()
            .contains(r#""status":"unavailable""#));
        assert!(report(&root, "policy00").is_err());
        assert!(report(&root, "../policy0").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}

#[cfg(test)]
mod stats_tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn residency_is_bounded_numeric_and_keeps_zero() {
        let parsed = parse_residency("3000000 0\n800000 18446744073709551615\n").unwrap();
        assert_eq!(
            parsed.into_iter().collect::<Vec<_>>(),
            vec![(800000, u64::MAX), (3000000, 0)]
        );
        for bad in [
            "",
            "2000 3",
            "0 3\n",
            "2000 -3\n",
            "2000 3 4\n",
            "2000 3\n2000 5\n",
            "2000 18446744073709551616\n",
            "2000 1\n\n",
        ] {
            assert!(parse_residency(bad).is_err(), "{bad:?}");
        }
        assert!(parse_residency(&format!("{}\n", " ".repeat(4096))).is_err());
        let over_rows = (1..=129).map(|i| format!("{i} 0\n")).collect::<String>();
        assert!(parse_residency(&over_rows).is_err());
    }

    #[test]
    fn selected_stats_distinguish_zero_unavailable_and_invalid() {
        let root = std::env::temp_dir().join(format!("eld-cpufreq-stats-{}", std::process::id()));
        let stats = root.join("policy0/stats");
        fs::create_dir_all(&stats).unwrap();
        fs::write(stats.join("total_trans"), "0\n").unwrap();
        let report = stats_report(&root, "policy0").unwrap();
        assert!(report.contains(r#""total_transitions":{"status":"observed","value":"0"}"#));
        assert!(report.contains(r#""time_in_state":{"status":"unavailable"}"#));
        symlink(stats.join("total_trans"), stats.join("time_in_state")).unwrap();
        assert!(stats_report(&root, "policy0")
            .unwrap()
            .contains(r#""time_in_state":{"status":"invalid"}"#));
        fs::remove_file(stats.join("time_in_state")).unwrap();
        fs::write(
            stats.join("time_in_state"),
            "3000000 0\n800000 18446744073709551615\n",
        )
        .unwrap();
        assert_eq!(
            stats_report(&root, "policy0").unwrap(),
            concat!(
                r#"{"schema_version":1,"kind":"cpufreq_stats","policy":"policy0","status":"observed","sample_relation":"separate_reads","continuity":"not_assessed","#,
                r#""total_transitions":{"status":"observed","value":"0"},"time_in_state":{"status":"observed","rows":["#,
                r#"{"frequency_khz":"800000","user_time_ticks":"18446744073709551615"},{"frequency_khz":"3000000","user_time_ticks":"0"}]}}"#,
            ),
        );
        fs::create_dir(root.join("policy1")).unwrap();
        symlink(&stats, root.join("policy1/stats")).unwrap();
        assert!(stats_report(&root, "policy1")
            .unwrap()
            .contains(r#""status":"invalid""#));
        assert!(stats_report(&root, "../policy0").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
