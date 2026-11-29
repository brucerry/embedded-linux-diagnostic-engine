//! Read only the selected policies from two global Linux THP sysfs attributes.
use crate::sysfs::bounded_text;
use std::path::Path;

const ENABLED: &[&str] = &["always", "madvise", "never"];
const DEFRAG: &[&str] = &["always", "defer", "defer+madvise", "madvise", "never"];

fn selected<'a>(raw: &'a str, allowed: &[&str]) -> Result<&'a str, &'static str> {
    let mut seen = Vec::new();
    let mut choice = None;
    for item in raw.split_ascii_whitespace() {
        let bracketed = item.strip_prefix('[').and_then(|s| s.strip_suffix(']'));
        let option = bracketed.unwrap_or(item);
        if !allowed.contains(&option) || seen.contains(&option) {
            return Err("invalid");
        }
        seen.push(option);
        if bracketed.is_some() && choice.replace(option).is_some() {
            return Err("invalid");
        }
    }
    choice.ok_or("invalid")
}

fn policy(path: &Path, allowed: &[&str]) -> String {
    match bounded_text(path).and_then(|raw| selected(&raw, allowed).map(str::to_owned)) {
        Ok(value) => format!(r#"{{"status":"observed","value":"{value}"}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn report(root: &Path) -> String {
    let enabled = policy(&root.join("enabled"), ENABLED);
    let defrag = policy(&root.join("defrag"), DEFRAG);
    format!(
        r#"{{"schema_version":1,"kind":"transparent_hugepage_policy","scope":"global_sysfs_settings_only","enabled":{enabled},"defrag":{defrag}}}"#
    )
}

pub(crate) fn run() {
    println!(
        "{}",
        report(Path::new("/sys/kernel/mm/transparent_hugepage"))
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::symlink};

    #[test]
    fn selected_policy_is_not_inferred_from_the_first_label() {
        assert_eq!(selected("always [madvise] never", ENABLED), Ok("madvise"));
        assert_eq!(
            selected("always defer [defer+madvise] madvise never", DEFRAG),
            Ok("defer+madvise")
        );
        for raw in [
            "always madvise never",
            "[always] [never]",
            "always [always] never",
            "always [vendor-policy]",
            "[never",
            "",
        ] {
            assert_eq!(selected(raw, ENABLED), Err("invalid"));
        }
    }

    #[test]
    fn global_fields_are_independent_and_symlinks_invalid() {
        let root = std::env::temp_dir().join(format!("eld-thp-policy-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        fs::write(root.join("enabled"), "always madvise [never]\n").unwrap();
        let snapshot = report(&root);
        assert!(snapshot.contains(r#""enabled":{"status":"observed","value":"never"}"#));
        assert!(snapshot.contains(r#""defrag":{"status":"unavailable"}"#));
        symlink(root.join("enabled"), root.join("defrag")).unwrap();
        assert!(report(&root).contains(r#""defrag":{"status":"invalid"}"#));
        fs::remove_dir_all(&root).unwrap();
    }
}
