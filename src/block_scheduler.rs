//! Read one Linux block queue scheduler label. Never opens the disk.
use crate::{
    block_stats::{identify, valid},
    sysfs::{attribute_status, open_attribute},
};
use std::{fs, io::Read, os::unix::fs::MetadataExt, path::Path};

const MAX_LABEL_BYTES: u64 = 4096;
type Reading<T> = Result<T, &'static str>;

#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Scheduler {
    NoneOnly,
    Listed { active: String, names: Vec<String> },
}

fn parse(raw: &[u8]) -> Reading<Scheduler> {
    if raw.is_empty() || raw.len() as u64 > MAX_LABEL_BYTES || !raw.ends_with(b"\n") {
        return Err("invalid");
    }
    let payload = &raw[..raw.len() - 1];
    if payload == b"none" {
        return Ok(Scheduler::NoneOnly);
    }
    if !payload.iter().all(|&b| b.is_ascii_graphic() || b == b' ') {
        return Err("invalid");
    }
    let text = std::str::from_utf8(payload).map_err(|_| "invalid")?;
    let mut active = None;
    let mut names = Vec::new();
    for token in text.split(' ').filter(|s| !s.is_empty()) {
        let (name, marked) = match token.strip_prefix('[').and_then(|s| s.strip_suffix(']')) {
            Some(name) => (name, true),
            None => (token, false),
        };
        if names.len() == 64
            || name.is_empty()
            || name.len() > 63
            || !name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
            || names.iter().any(|n| n == name)
        {
            return Err("invalid");
        }
        if marked && active.replace(name.to_owned()).is_some() {
            return Err("invalid");
        }
        names.push(name.to_owned());
    }
    Ok(Scheduler::Listed {
        active: active.ok_or("invalid")?,
        names,
    })
}

pub(crate) fn sample(root: &Path, disk: &str) -> Reading<Scheduler> {
    if !valid(disk) {
        return Err("invalid");
    }
    let identity = identify(root, disk)?;
    let queue = identity.0.join("queue");
    let queue_id = || {
        let meta = fs::symlink_metadata(&queue).map_err(attribute_status)?;
        meta.is_dir()
            .then_some((meta.dev(), meta.ino()))
            .ok_or("invalid")
    };
    let before = queue_id()?;
    let mut bytes = Vec::new();
    let read = open_attribute(&queue.join("scheduler"))
        .map_err(attribute_status)
        .and_then(|file| {
            file.take(MAX_LABEL_BYTES + 1)
                .read_to_end(&mut bytes)
                .map_err(attribute_status)
        });
    if identify(root, disk) != Ok(identity) || queue_id() != Ok(before) {
        return Err("changed");
    }
    read?;
    parse(&bytes)
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    if !valid(name) {
        return Err("expected one Linux whole-disk name".into());
    }
    let result = match sample(Path::new("/sys"), name) {
        Ok(Scheduler::NoneOnly) => {
            r#"{"status":"observed","form":"none_only","active":"none","listed":null}"#.to_owned()
        }
        Ok(Scheduler::Listed { active, names }) => {
            let listed = names
                .iter()
                .map(|item| format!(r#""{item}""#))
                .collect::<Vec<_>>()
                .join(",");
            format!(
                r#"{{"status":"observed","form":"bracketed_list","active":"{active}","listed":[{listed}]}}"#
            )
        }
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    };
    println!(
        r#"{{"schema_version":1,"kind":"linux_block_scheduler","scope":"kernel_queue_scheduler_labels_only","device":"{name}","device_opened":false,"state_change":"none","result":{result}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn kernel_forms_distinguish_none_only_and_selectable_none() {
        assert_eq!(parse(b"none\n"), Ok(Scheduler::NoneOnly));
        assert_eq!(
            parse(b"[none] mq-deadline kyber \n"),
            Ok(Scheduler::Listed {
                active: "none".into(),
                names: vec!["none".into(), "mq-deadline".into(), "kyber".into()]
            })
        );
        assert_eq!(
            parse(b"none [mq-deadline] \n"),
            Ok(Scheduler::Listed {
                active: "mq-deadline".into(),
                names: vec!["none".into(), "mq-deadline".into()]
            })
        );
        for bad in [
            b"none".as_slice(),
            b"none\r\n",
            b"none kyber\n",
            b"[none] [kyber]\n",
            b"[none] none\n",
            b"[[none]]\n",
            b"[none] foo.bar\n",
            b"[none]\n\n",
        ] {
            assert_eq!(parse(bad), Err("invalid"));
        }
        assert_eq!(parse(&vec![b'a'; 4097]), Err("invalid"));
    }

    #[test]
    fn whole_disk_attribute_preserves_absent_and_refuses_symlink() {
        let root = std::env::temp_dir().join(format!("eld-scheduler-{}", std::process::id()));
        let queue = root.join("devices/virtual/block/test0/queue");
        fs::create_dir_all(&queue).unwrap();
        fs::create_dir(root.join("block")).unwrap();
        symlink("../devices/virtual/block/test0", root.join("block/test0")).unwrap();
        assert_eq!(sample(&root, "test0"), Err("unavailable"));
        fs::write(queue.join("scheduler"), b"none\n").unwrap();
        assert_eq!(sample(&root, "test0"), Ok(Scheduler::NoneOnly));
        fs::remove_file(queue.join("scheduler")).unwrap();
        symlink("other", queue.join("scheduler")).unwrap();
        assert_eq!(sample(&root, "test0"), Err("invalid"));
        assert_eq!(sample(&root, "../test0"), Err("invalid"));
        fs::remove_dir_all(root).unwrap();
    }
}
