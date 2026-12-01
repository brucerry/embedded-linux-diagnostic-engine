//! Report membership Linux exposes for one PCI function, not DMA isolation.
use crate::{pcie::bdf, sysfs::attribute_status};
use std::{
    fs,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

const MAX_MEMBERS: usize = 1024;
type Id = (u64, u64);
type Link = (PathBuf, Id, PathBuf, Id, u32);
type Members = (Vec<String>, usize);

fn dir_id(path: &Path) -> Result<Id, &'static str> {
    let meta = fs::symlink_metadata(path).map_err(attribute_status)?;
    meta.is_dir()
        .then_some((meta.dev(), meta.ino()))
        .ok_or("invalid")
}

fn resolve(
    index: &Path,
    devices: &Path,
    groups: &Path,
    selected: &str,
) -> Result<Link, &'static str> {
    let dev = fs::canonicalize(index.join(selected)).map_err(attribute_status)?;
    if !dev.starts_with(devices) || dev.file_name().and_then(|x| x.to_str()) != Some(selected) {
        return Err("invalid");
    }
    let dev_id = dir_id(&dev)?;
    let link = dev.join("iommu_group");
    if !fs::symlink_metadata(&link)
        .map_err(attribute_status)?
        .file_type()
        .is_symlink()
    {
        return Err("invalid");
    }
    let group = fs::canonicalize(link).map_err(attribute_status)?;
    let ordinal = group
        .file_name()
        .and_then(|s| s.to_str())
        .ok_or("invalid")?;
    let group_id = ordinal.parse::<u32>().map_err(|_| "invalid")?;
    if group.parent() != Some(groups) || ordinal != group_id.to_string() {
        return Err("invalid");
    }
    let id = dir_id(&group)?;
    Ok((dev, dev_id, group, id, group_id))
}

fn list(
    group: &Path,
    pci_index: &Path,
    devices: &Path,
    selected: &str,
    dev: &Path,
) -> Result<Members, &'static str> {
    let dir = group.join("devices");
    let before = dir_id(&dir)?;
    let mut members = Vec::new();
    let mut other = 0;
    for (count, child) in fs::read_dir(&dir).map_err(attribute_status)?.enumerate() {
        if count >= MAX_MEMBERS {
            return Err("limit_exceeded");
        }
        let child = child.map_err(attribute_status)?;
        if !child.file_type().map_err(attribute_status)?.is_symlink() {
            return Err("invalid");
        }
        let target = fs::canonicalize(child.path()).map_err(attribute_status)?;
        if !target.starts_with(devices) {
            return Err("invalid");
        }
        dir_id(&target)?;
        let name = child.file_name();
        match name.to_str().and_then(|v| bdf(v).ok().filter(|id| id == v)) {
            Some(name) => {
                if fs::canonicalize(pci_index.join(&name)).ok().as_ref() != Some(&target)
                    || (name == selected && target != dev)
                {
                    return Err("changed");
                }
                members.push(name);
            }
            None => other += 1,
        }
    }
    if dir_id(&dir) != Ok(before) || !members.iter().any(|m| m == selected) {
        return Err("changed");
    }
    members.sort_unstable();
    Ok((members, other))
}

fn report(index: &Path, devices: &Path, groups: &Path, selected: &str) -> Result<String, String> {
    let selected = bdf(selected)?;
    let result = (|| {
        let first = resolve(index, devices, groups, &selected)?;
        let a = list(&first.2, index, devices, &selected, &first.0);
        let b = list(&first.2, index, devices, &selected, &first.0);
        if a != b || resolve(index, devices, groups, &selected).as_ref() != Ok(&first) {
            return Err("changed");
        }
        let (members, other) = a?;
        Ok(format!(r#"{{"status":"observed","group":{},"pci_members":{members:?},"other_members":{other}}}"#,first.4))
    })().unwrap_or_else(|status| format!(r#"{{"status":"{status}"}}"#));
    Ok(format!(
        r#"{{"schema_version":1,"kind":"linux_pci_iommu_membership","device":"{selected}","scope":"one_kernel_group","result":{result}}}"#
    ))
}

pub(crate) fn run(selected: &str) -> Result<(), String> {
    println!(
        "{}",
        report(
            Path::new("/sys/bus/pci/devices"),
            Path::new("/sys/devices"),
            Path::new("/sys/kernel/iommu_groups"),
            selected
        )?
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn ties_selected_function_and_members_to_one_real_group() {
        let root = std::env::temp_dir().join(format!("eld-iommu-{}", std::process::id()));
        let index = root.join("pci");
        let devices = root.join("sys-devices");
        let groups = root.join("groups");
        let target = devices.join("0000:00:01.0");
        let sibling = devices.join("0000:00:01.1");
        let platform = devices.join("synthetic");
        let group = groups.join("0");
        for p in [&target, &sibling, &platform, &index, &group.join("devices")] {
            fs::create_dir_all(p).unwrap();
        }
        symlink(&target, index.join("0000:00:01.0")).unwrap();
        symlink(&sibling, index.join("0000:00:01.1")).unwrap();
        let read = || report(&index, &devices, &groups, "0000:00:01.0").unwrap();
        assert!(read().contains(r#""status":"unavailable""#));
        symlink(&group, target.join("iommu_group")).unwrap();
        assert!(read().contains(r#""status":"changed""#));
        symlink(&sibling, group.join("devices/0000:00:01.1")).unwrap();
        symlink(&target, group.join("devices/0000:00:01.0")).unwrap();
        symlink(&platform, group.join("devices/synthetic")).unwrap();
        assert!(read().contains(
            r#""group":0,"pci_members":["0000:00:01.0", "0000:00:01.1"],"other_members":1"#
        ));
        fs::remove_file(group.join("devices/0000:00:01.1")).unwrap();
        symlink(&target, group.join("devices/0000:00:01.1")).unwrap();
        assert!(read().contains(r#""status":"changed""#));
        fs::remove_dir_all(root).unwrap();
    }
}
