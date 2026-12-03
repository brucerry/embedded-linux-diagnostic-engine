//! Read the kernel's SMT snapshot without changing CPU policy.
use crate::{
    pcie_health::json_string,
    sysfs::{attribute_status, bounded_text, name_digits},
};
use std::{fs, os::unix::fs::MetadataExt, path::Path};

fn identity(path: &Path) -> Result<(u64, u64), &'static str> {
    let m = fs::symlink_metadata(path).map_err(attribute_status)?;
    if !m.is_dir() {
        return Err("invalid");
    }
    Ok((m.dev(), m.ino()))
}

fn field<T>(value: Result<T, &'static str>, format_value: impl FnOnce(T) -> String) -> String {
    match value {
        Ok(x) => format!(r#"{{"status":"observed","value":{}}}"#, format_value(x)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path) -> String {
    let dir = root.join("smt");
    let result = (|| {
        let before = identity(&dir)?;
        let active = field(
            bounded_text(&dir.join("active")).and_then(|v| match v.as_str() {
                "0" => Ok(false),
                "1" => Ok(true),
                _ => Err("invalid"),
            }),
            |v| v.to_string(),
        );
        let policy = field(
            bounded_text(&dir.join("control")).and_then(|v| match v.as_str() {
                "on" | "off" | "forceoff" | "notsupported" | "notimplemented" => Ok(v),
                // Kernels with a partially enabled SMT policy may expose the configured limit.
                num if name_digits(num) && !num.starts_with('0') && num.parse::<i32>().is_ok() => {
                    Ok(v)
                }
                _ => Err("invalid"),
            }),
            |v| json_string(&v),
        );
        if identity(&dir).ok() != Some(before) {
            return Err("changed");
        }
        Ok(format!(
            r#"{{"status":"observed","active":{active},"control_policy":{policy}}}"#
        ))
    })()
    .unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    format!(
        r#"{{"schema_version":1,"kind":"linux_cpu_smt","scope":"kernel_smt_status","sample_relation":"separate_reads","state_change":"none","topology_verified":false,"result":{result}}}"#
    )
}

pub(crate) fn run() {
    println!("{}", report(Path::new("/sys/devices/system/cpu")));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn active_is_independent_from_policy_and_unavailable() {
        let root = std::env::temp_dir().join(format!("eld-cpu-smt-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        assert!(report(&root).contains(r#""result":{"status":"unavailable"}"#));
        let smt = root.join("smt");
        fs::create_dir(&smt).unwrap();
        fs::write(smt.join("active"), "0\n").unwrap();
        fs::write(smt.join("control"), "on\n").unwrap();
        let r = report(&root);
        assert!(r.contains(r#""active":{"status":"observed","value":false}"#));
        assert!(r.contains(r#""control_policy":{"status":"observed","value":"on"}"#));
        fs::write(smt.join("active"), "2\n").unwrap();
        fs::write(smt.join("control"), "notimplemented\n").unwrap();
        let r = report(&root);
        assert!(r.contains(r#""active":{"status":"invalid"}"#));
        assert!(r.contains(r#""control_policy":{"status":"observed","value":"notimplemented"}"#));
        fs::write(smt.join("control"), "4\n").unwrap();
        assert!(report(&root).contains(r#""control_policy":{"status":"observed","value":"4"}"#));
        for bad in ["04", "-1", "0", "2147483648"] {
            fs::write(smt.join("control"), bad).unwrap();
            assert!(report(&root).contains(r#""control_policy":{"status":"invalid"}"#));
        }
        fs::remove_file(smt.join("control")).unwrap();
        symlink(smt.join("active"), smt.join("control")).unwrap();
        assert!(report(&root).contains(r#""control_policy":{"status":"invalid"}"#));
        assert_eq!(fs::read(smt.join("active")).unwrap(), b"2\n");
        fs::remove_dir_all(&root).unwrap();
    }
}
