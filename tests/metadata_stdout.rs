#![cfg(target_os = "linux")]

use std::fs::OpenOptions;
use std::os::unix::{io::OwnedFd, net::UnixStream};
use std::process::{Command, Stdio};

const COMMANDS: &[&[&str]] = &[
    &[],
    &["--help"],
    &["pcie", "-h"],
    &["cpu", "availability", "--help"],
    &["capabilities", "--help"],
    &["capabilities"],
    &["--version"],
];

#[test]
fn metadata_does_not_panic_when_its_reader_has_closed() {
    for args in COMMANDS {
        let (reader, writer) = UnixStream::pair().unwrap();
        drop(reader);
        let output = Command::new(env!("CARGO_BIN_EXE_eld-engine"))
            .args(*args)
            .stdout(Stdio::from(OwnedFd::from(writer)))
            .stderr(Stdio::piped())
            .output()
            .unwrap();
        assert!(output.status.success(), "{args:?}: {output:?}");
        assert!(output.stderr.is_empty(), "{args:?}: {output:?}");
    }
}

#[test]
fn unexpected_stdout_write_failures_still_fail() {
    for args in COMMANDS {
        let full = OpenOptions::new().write(true).open("/dev/full").unwrap();
        let output = Command::new(env!("CARGO_BIN_EXE_eld-engine"))
            .args(*args)
            .stdout(Stdio::from(full))
            .stderr(Stdio::piped())
            .output()
            .unwrap();
        let err = String::from_utf8(output.stderr).unwrap();
        assert_eq!(output.status.code(), Some(1), "{args:?}: {err}");
        assert!(err.starts_with("Error: could not write CLI metadata to stdout: "));
        assert!(!err.contains("panicked"));
    }
}
