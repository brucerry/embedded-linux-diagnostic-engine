//! Observe cumulative kernel counts for one explicitly selected numeric IRQ.
use crate::sysfs::{attribute_status, name_digits, open_attribute};
use std::{collections::BTreeSet, io::Read, path::Path};

const MAX_INPUT: usize = 2 * 1024 * 1024;
const MAX_CPUS: usize = 4096;

fn counts(raw: &str, selected: u64) -> Result<Vec<(u32, u64)>, &'static str> {
    if raw.len() > MAX_INPUT {
        return Err("limit_exceeded");
    }
    if raw.trim().is_empty() {
        return Err("unavailable");
    }
    if !raw.ends_with('\n') {
        return Err("invalid");
    }
    let mut lines = raw.lines();
    let mut cpus = Vec::new();
    let mut seen = BTreeSet::new();
    for label in lines.next().ok_or("invalid")?.split_ascii_whitespace() {
        if cpus.len() >= MAX_CPUS {
            return Err("limit_exceeded");
        }
        let digits = label.strip_prefix("CPU").ok_or("invalid")?;
        let cpu = digits.parse::<u32>().map_err(|_| "invalid")?;
        if digits != cpu.to_string() || !seen.insert(cpu) {
            return Err("invalid");
        }
        cpus.push(cpu);
    }
    if cpus.is_empty() {
        return Err("invalid");
    }

    let number = selected.to_string();
    let mut result = None;
    for line in lines {
        let (label, fields) = match line.split_once(':') {
            Some(parts) => parts,
            None => continue,
        };
        if label.trim() != number {
            continue;
        }
        if result.is_some() {
            return Err("invalid");
        }
        let mut fields = fields.split_ascii_whitespace();
        let mut by_cpu = Vec::with_capacity(cpus.len());
        for cpu in &cpus {
            let text = fields
                .next()
                .filter(|value| name_digits(value))
                .ok_or("invalid")?;
            let count = text.parse::<u64>().map_err(|_| "invalid")?;
            by_cpu.push((*cpu, count));
        }
        by_cpu.sort_unstable_by_key(|row| row.0);
        result = Some(by_cpu);
    }
    result.ok_or("unavailable")
}

fn read_counts(path: &Path, selected: u64) -> Result<Vec<(u32, u64)>, &'static str> {
    let mut raw = String::new();
    open_attribute(path)
        .map_err(attribute_status)?
        .take((MAX_INPUT + 1) as u64)
        .read_to_string(&mut raw)
        .map_err(attribute_status)?;
    counts(&raw, selected)
}

pub(crate) fn run(irq: u64) {
    let result = match read_counts(Path::new("/proc/interrupts"), irq) {
        Ok(rows) => format!(
            r#"{{"status":"observed","cpus":[{}]}}"#,
            rows.iter()
                .map(|(cpu, count)| format!(r#"{{"cpu":{cpu},"count":"{count}"}}"#))
                .collect::<Vec<_>>()
                .join(",")
        ),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_irq_counts","irq":{irq},"scope":"explicit_irq_only","sample_relation":"single_proc_read","result":{result}}}"#
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn count_snapshot_maps_sparse_headers_and_keeps_zero_and_full_unsigned_values() {
        let raw = " CPU8 CPU0 CPU13\n 42: 9007199254740993 0 18446744073709551615 IR-PCI-MSI irq42\n NMI: 4 3 3 special\n";
        assert_eq!(
            counts(raw, 42),
            Ok(vec![(0, 0), (8, 9_007_199_254_740_993), (13, u64::MAX)])
        );
        assert_eq!(counts(raw, 4), Err("unavailable"));
        assert_eq!(counts("", 42), Err("unavailable"));
    }

    #[test]
    fn malformed_or_incomplete_selected_rows_are_not_reported() {
        for data in [
            " CPU0 CPU0\n 42: 1 2 edge\n",
            " CPU00 CPU1\n 42: 1 2 edge\n",
            " CPU0 CPU1\n 42: 1 edge\n",
            " CPU0\n 42: 18446744073709551616 edge\n",
            " CPU0\n 42: +2 edge\n",
            " CPU0\n 42: 2 edge",
            " CPU0\n 42: 2 edge\n 42: 2 edge\n",
        ] {
            assert_eq!(counts(data, 42), Err("invalid"), "{data:?}");
        }
        let huge = format!("{}\n", " ".repeat(MAX_INPUT));
        assert_eq!(counts(&huge, 42), Err("limit_exceeded"));
    }
}
