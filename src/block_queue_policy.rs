//! Read-only kernel queue policy labels, not a tuning or benchmark API.
use crate::{block_stats::valid, block_transfer_limits::sample_labels};
use std::path::Path;

fn affinity(value: Result<u64, &'static str>) -> Result<&'static str, &'static str> {
    match value? {
        0 => Ok("none"),
        1 => Ok("submitting_cpu_group"),
        2 => Ok("submitting_cpu"),
        _ => Err("invalid"),
    }
}

fn reading<T: std::fmt::Display>(value: Result<T, &'static str>, unit: &str) -> String {
    match value {
        Ok(v) => format!(r#"{{"status":"observed","unit":"{unit}","value":"{v}"}}"#),
        Err(s) => format!(r#"{{"status":"{s}"}}"#),
    }
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    if !valid(name) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample_labels(
        Path::new("/sys"),
        name,
        [
            ("read_ahead_kb", 1024),
            ("nr_requests", 1),
            ("rq_affinity", 1),
        ],
    ) {
        Ok([read_ahead, requests, completion]) => {
            let read_ahead = reading(read_ahead, "bytes");
            let requests = reading(requests, "count");
            let completion = reading(affinity(completion), "policy");
            format!(
                r#"{{"status":"observed","read_ahead":{read_ahead},"request_allocation_limit":{requests},"completion_affinity":{completion}}}"#
            )
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_queue_policy","scope":"kernel_queue_policy_labels_only","sample_relation":"separate_reads","device":"{name}","device_opened":false,"state_change":"none","result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn affinity_states_distinguish_none_missing_and_invalid() {
        assert_eq!(affinity(Ok(0)), Ok("none"));
        assert_eq!(affinity(Ok(1)), Ok("submitting_cpu_group"));
        assert_eq!(affinity(Ok(2)), Ok("submitting_cpu"));
        assert_eq!(affinity(Ok(3)), Err("invalid"));
        assert_eq!(affinity(Err("unavailable")), Err("unavailable"));
    }
}
