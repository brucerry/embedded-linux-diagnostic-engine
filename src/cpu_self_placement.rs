//! Parse only the calling thread's scheduler/cpuset list labels. No topology claims.
use crate::{numa::ids, sysfs::attribute_status};
use std::{fs::File, io::Read};

const MAX_STATUS: usize = 64 * 1024;
type Reading = Result<Vec<u32>, &'static str>;

fn field(text: &str, label: &str, max: usize) -> Reading {
    let mut values = text.lines().filter_map(|line| line.strip_prefix(label));
    let raw = values.next().ok_or("unavailable")?;
    if values.next().is_some() {
        return Err("invalid");
    }
    ids(raw, max, false)
}

fn placement(bytes: &[u8]) -> (Reading, Reading) {
    let text = match std::str::from_utf8(bytes) {
        Ok(text) if bytes.len() <= MAX_STATUS && text.ends_with('\n') => text,
        _ => return (Err("invalid"), Err("invalid")),
    };
    (
        field(text, "Cpus_allowed_list:", 8192),
        field(text, "Mems_allowed_list:", 1024),
    )
}

fn observation(result: Reading) -> String {
    match result {
        Ok(ids) => format!(r#"{{"status":"observed","ids":{ids:?}}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn read() -> Result<Vec<u8>, &'static str> {
    let mut bytes = Vec::new();
    File::open("/proc/thread-self/status")
        .map_err(attribute_status)?
        .take((MAX_STATUS + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(attribute_status)?;
    Ok(bytes)
}

pub(crate) fn run() {
    let (cpus, mems) = match read() {
        Ok(bytes) => placement(&bytes),
        Err(status) => (Err(status), Err(status)),
    };
    let (cpus, mems) = (observation(cpus), observation(mems));
    println!(
        r#"{{"schema_version":1,"kind":"linux_cpu_self_placement","scope":"calling_thread_only","source":"proc_thread_self_status","state_change":"none","host_topology_assessed":false,"cpu_allowance":{cpus},"memory_node_allowance":{mems}}}"#
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sparse_masks_do_not_assume_contiguous_ids_or_host_topology() {
        let row = b"Cpus_allowed:\tffffff\nCpus_allowed_list:\t2,6-7\nMems_allowed_list:\t0,3\n";
        assert_eq!(placement(row), (Ok(vec![2, 6, 7]), Ok(vec![0, 3])));
    }

    #[test]
    fn malformed_and_missing_remain_distinct_from_zero() {
        assert_eq!(
            placement(b"Cpus_allowed_list:\t0\nMems_allowed_list:\t\n"),
            (Ok(vec![0]), Err("invalid"))
        );
        assert_eq!(
            placement(b"Cpus_allowed_list:\t0\n"),
            (Ok(vec![0]), Err("unavailable"))
        );
        assert_eq!(
            placement(b"Cpus_allowed_list:\t0\nCpus_allowed_list:\t1\nMems_allowed_list:\t0\n"),
            (Err("invalid"), Ok(vec![0]))
        );
    }

    #[test]
    fn bounds_reject_truncation_overlaps_and_expansions() {
        assert_eq!(
            placement(b"Cpus_allowed_list:\t0"),
            (Err("invalid"), Err("invalid"))
        );
        assert_eq!(
            placement(b"Cpus_allowed_list:\t0-8192\nMems_allowed_list:\t0-2,2-3\n"),
            (Err("invalid"), Err("invalid"))
        );
        assert_eq!(
            placement(&vec![b'\n'; MAX_STATUS + 1]),
            (Err("invalid"), Err("invalid"))
        );
    }
}
