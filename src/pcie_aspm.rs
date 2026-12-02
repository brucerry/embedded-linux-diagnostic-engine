//! Read the global PCIe ASPM policy without querying or changing any link.
use crate::sysfs::bounded_text;
use std::path::Path;

const POLICIES: [&str; 4] = ["default", "performance", "powersave", "powersupersave"];

fn selected(raw: &str) -> Result<&str, &'static str> {
    let mut seen = [false; POLICIES.len()];
    let mut choice = None;
    for item in raw.split_ascii_whitespace() {
        let bracketed = item.strip_prefix('[').and_then(|s| s.strip_suffix(']'));
        let option = bracketed.unwrap_or(item);
        let index = POLICIES
            .iter()
            .position(|name| *name == option)
            .ok_or("invalid")?;
        if seen[index] || (bracketed.is_some() && choice.replace(option).is_some()) {
            return Err("invalid");
        }
        seen[index] = true;
    }
    choice.ok_or("invalid")
}

fn report(path: &Path) -> String {
    let field = match bounded_text(path).and_then(|raw| selected(&raw).map(str::to_owned)) {
        Ok(value) => format!(r#"{{"status":"observed","value":"{value}"}}"#),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    format!(
        r#"{{"schema_version":1,"kind":"pcie_aspm_policy","scope":"global_sysfs_setting_only","policy":{field},"link_state":"not_assessed","power":"not_assessed","execution":"none"}}"#
    )
}

pub(crate) fn run() {
    println!(
        "{}",
        report(Path::new("/sys/module/pcie_aspm/parameters/policy"))
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::symlink};

    #[test]
    fn exact_single_selection_only() {
        assert_eq!(
            selected("default performance [powersave] powersupersave \n"),
            Ok("powersave")
        );
        assert_eq!(selected("[default] performance powersave"), Ok("default"));
        for bad in [
            "",
            "default powersave",
            "[default] [performance]",
            "default [default]",
            "[powersave",
            "[vendor]",
            "[default] unknown",
        ] {
            assert_eq!(selected(bad), Err("invalid"), "{bad}");
        }
    }

    #[test]
    fn attribute_absence_and_nonregular_input_do_not_become_default() {
        let dir = std::env::temp_dir().join(format!("eld-pcie-aspm-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let attr = dir.join("policy");
        assert!(report(&attr).contains(r#""policy":{"status":"unavailable"}"#));
        fs::write(&attr, "[performance] default powersave\n").unwrap();
        assert!(report(&attr).contains(r#""policy":{"status":"observed","value":"performance"}"#));
        let link = dir.join("alias");
        symlink(&attr, &link).unwrap();
        assert!(report(&link).contains(r#""policy":{"status":"invalid"}"#));
        fs::remove_dir_all(&dir).unwrap();
    }
}
