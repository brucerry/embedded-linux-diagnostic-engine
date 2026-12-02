//! Selected, read-only Linux ETHTOOL_GDRVINFO metadata; no packet I/O.
use crate::network_driver_capture::metadata_fields;

const IFNAME: usize = 16;

fn name_ok(name: &str) -> bool {
    !name.is_empty()
        && name.len() < IFNAME
        && name != "."
        && name != ".."
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'))
}

#[cfg(all(
    target_os = "linux",
    target_endian = "little",
    target_pointer_width = "64",
    any(target_arch = "x86_64", target_arch = "aarch64"),
    any(target_env = "gnu", target_env = "musl")
))]
mod platform {
    use super::IFNAME;
    pub(super) const SUPPORTED: bool = true;
    use std::ffi::{c_void, CString};
    use std::io;
    use std::os::raw::{c_char, c_int, c_uint};
    use std::os::unix::io::AsRawFd;

    #[cfg(target_env = "gnu")]
    type Request = std::os::raw::c_ulong;
    #[cfg(target_env = "musl")]
    type Request = c_int;

    extern "C" {
        fn ioctl(fd: c_int, request: Request, ...) -> c_int;
        fn if_nametoindex(interface: *const c_char) -> c_uint;
    }

    const GDRVINFO: u32 = 3;
    const SIOCETHTOOL: Request = 0x8946;

    // LP64 UAPI ifreq has a 16-byte name and a 24-byte union at offset 16.
    // We use only ifr_data, the pointer at the beginning of that union.
    #[repr(C)]
    struct Ifreq {
        name: [u8; IFNAME],
        data: *mut c_void,
        union_tail: [u8; 16],
    }

    #[repr(C)]
    struct DriverInfo {
        cmd: u32,
        bytes: [u8; 192],
    }

    const _: [(); 40] = [(); std::mem::size_of::<Ifreq>()];
    const _: [(); 8] = [(); std::mem::align_of::<Ifreq>()];
    const _: [(); 196] = [(); std::mem::size_of::<DriverInfo>()];

    fn error_status(error: io::Error) -> &'static str {
        match error.raw_os_error() {
            Some(19) | Some(6) => "unavailable",             // ENODEV, ENXIO
            Some(1) | Some(13) => "inaccessible",            // EPERM, EACCES
            Some(95) | Some(25) | Some(38) => "unsupported", // EOPNOTSUPP, ENOTTY, ENOSYS
            _ => "unavailable",
        }
    }

    pub(super) fn query(name: &str) -> Result<[u8; 196], &'static str> {
        let c_name = CString::new(name).map_err(|_| "invalid")?;
        // Safety: CString is NUL-terminated and kept alive for both calls.
        let before = unsafe { if_nametoindex(c_name.as_ptr()) };
        if before == 0 {
            return Err(error_status(io::Error::last_os_error()));
        }
        let sock = crate::linux_socket::open(2, 2, 0).map_err(error_status)?;
        let mut info = DriverInfo {
            cmd: GDRVINFO,
            bytes: [0; 192],
        };
        let mut req = Ifreq {
            name: [0; IFNAME],
            data: (&mut info as *mut DriverInfo).cast(),
            union_tail: [0; 16],
        };
        req.name[..name.len()].copy_from_slice(name.as_bytes());
        // Safety: this native ABI is restricted above. The kernel sees one fixed,
        // initialized 196-byte driver-info output record and one fixed request.
        if unsafe { ioctl(sock.as_raw_fd(), SIOCETHTOOL, &mut req as *mut Ifreq) } < 0 {
            return Err(error_status(io::Error::last_os_error()));
        }
        let after = unsafe { if_nametoindex(c_name.as_ptr()) };
        if before != after {
            return Err("changed");
        }
        if info.cmd != GDRVINFO {
            return Err("invalid");
        }
        let mut record = [0; 196];
        record[..4].copy_from_slice(&GDRVINFO.to_le_bytes());
        record[4..132].copy_from_slice(&info.bytes[..128]);
        Ok(record)
    }
}

#[cfg(not(all(
    target_os = "linux",
    target_endian = "little",
    target_pointer_width = "64",
    any(target_arch = "x86_64", target_arch = "aarch64"),
    any(target_env = "gnu", target_env = "musl")
)))]
mod platform {
    pub(super) const SUPPORTED: bool = false;
    pub(super) fn query(_interface: &str) -> Result<[u8; 196], &'static str> {
        Err("unsupported")
    }
}

pub(crate) const SUPPORTED: bool = platform::SUPPORTED;

fn report(
    name: &str,
    getter: impl FnOnce(&str) -> Result<[u8; 196], &'static str>,
) -> Result<String, String> {
    if !name_ok(name) {
        return Err("expected a single canonical Linux interface name".into());
    }
    let base = format!(
        r#"{{"schema_version":1,"kind":"linux_network_driver_info","interface":"{name}","scope":"driver_reported_labels_only","state_change":"none""#
    );
    Ok(match getter(name) {
        Ok(raw) => format!(r#"{base},"status":"observed",{}}}"#, metadata_fields(&raw)),
        Err(status) => format!(r#"{base},"status":"{status}"}}"#),
    })
}

pub(crate) fn run(name: &str) -> Result<(), String> {
    println!("{}", report(name, platform::query)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selected_query_redacts_arbitrary_bus_and_preserves_missing_firmware() {
        let mut raw = [0; 196];
        raw[4..9].copy_from_slice(b"igc-x");
        raw[100..111].copy_from_slice(b"private-bus");
        let r = report("eth0.10", |name| {
            assert_eq!(name, "eth0.10");
            Ok(raw)
        })
        .unwrap();
        assert!(r.contains(r#""driver":{"status":"observed","value":"igc-x"}"#));
        assert!(r.contains(r#""firmware_label":{"status":"unavailable"}"#));
        assert!(r.contains(r#""pci_bdf":{"status":"not_pcie_bdf"}"#));
        assert!(!r.contains("private-bus"));
        assert!(report("eth0", |_| Err("changed"))
            .unwrap()
            .contains(r#""status":"changed""#));
        for name in ["..", "../eth0", "eth0;cmd", "", "1234567890123456"] {
            assert!(report(name, |_| panic!("invalid interface queried")).is_err());
        }
    }
}
