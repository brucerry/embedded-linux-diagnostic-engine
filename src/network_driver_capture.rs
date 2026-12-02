//! Offline decode of one saved little-endian Linux ethtool driver-info record.
use crate::{pcie::bdf, pcie_health::json_string};
use std::io::{self, Read};

const BYTES: usize = 196;
const GET_DRIVER_INFO: u32 = 3;

fn label(raw: &[u8]) -> Result<Option<&str>, ()> {
    let end = raw.iter().position(|&b| b == 0).ok_or(())?;
    let text = std::str::from_utf8(&raw[..end]).map_err(|_| ())?.trim();
    if !text.bytes().all(|b| b.is_ascii_graphic() || b == b' ') {
        return Err(());
    }
    Ok((!text.is_empty() && !text.eq_ignore_ascii_case("n/a")).then_some(text))
}

fn field(raw: &[u8], pci_only: bool) -> String {
    match label(raw) {
        Ok(Some(text)) => {
            let value = if pci_only {
                bdf(text).ok()
            } else {
                Some(text.to_owned())
            };
            match value {
                Some(value) => {
                    format!(r#"{{"status":"observed","value":{}}}"#, json_string(&value))
                }
                None => r#"{"status":"not_pcie_bdf"}"#.to_owned(),
            }
        }
        Ok(None) => r#"{"status":"unavailable"}"#.to_owned(),
        Err(()) => r#"{"status":"invalid"}"#.to_owned(),
    }
}

pub(crate) fn metadata_fields(bytes: &[u8; BYTES]) -> String {
    format!(
        r#""driver":{},"driver_version":{},"firmware_label":{},"pci_bdf":{}"#,
        field(&bytes[4..36], false),
        field(&bytes[36..68], false),
        field(&bytes[68..100], false),
        field(&bytes[100..132], true)
    )
}

fn decode(source: impl Read) -> Result<String, String> {
    let mut bytes = Vec::with_capacity(BYTES + 1);
    source
        .take((BYTES + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| format!("cannot read saved driver-info capture: {e}"))?;
    if bytes.len() != BYTES || bytes[..4] != GET_DRIVER_INFO.to_le_bytes() {
        return Err("expected exactly one 196-byte little-endian ETHTOOL_GDRVINFO capture".into());
    }
    Ok(format!(
        concat!(
            r#"{{"schema_version":1,"kind":"offline_network_driver_info","status":"decoded","#,
            r#"{},"device_sampled":false}}"#
        ),
        metadata_fields(
            bytes
                .as_slice()
                .try_into()
                .map_err(|_| "unexpected driver record length")?
        )
    ))
}

pub(crate) fn run() -> Result<(), String> {
    println!("{}", decode(io::stdin().lock())?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn distinguishes_driver_firmware_and_primary_pci_id_without_echoing_other_bus_addresses() {
        let mut raw = [0; BYTES];
        raw[..4].copy_from_slice(&GET_DRIVER_INFO.to_le_bytes());
        raw[4..9].copy_from_slice(b"ixgbe");
        raw[68..71].copy_from_slice(b"N/A");
        raw[100..112].copy_from_slice(b"0000:0a:00.0");
        let report = decode(&raw[..]).unwrap();
        assert!(report.contains(r#""driver":{"status":"observed","value":"ixgbe"}"#));
        assert!(report.contains(r#""firmware_label":{"status":"unavailable"}"#));
        assert!(report.contains(r#""pci_bdf":{"status":"observed","value":"0000:0a:00.0"}"#));
        raw[100..112].copy_from_slice(b"private-busX");
        raw[36..68].fill(b'x');
        let report = decode(&raw[..]).unwrap();
        assert!(report.contains(r#""driver_version":{"status":"invalid"}"#));
        assert!(report.contains(r#""pci_bdf":{"status":"not_pcie_bdf"}"#));
        assert!(!report.contains("private-bus"));
        assert!(decode(&raw[..BYTES - 1]).is_err());
        raw[0] = 4;
        assert!(decode(&raw[..]).is_err());
    }
}
