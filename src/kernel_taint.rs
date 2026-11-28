//! Read the kernel's own diagnostic bitmask without reading logs or changing flags.
use crate::sysfs::{bounded_text, name_digits};
use std::path::Path;

// Kernel documentation currently assigns bits 0 through 19. Preserve newer
// or vendor-specific bits numerically without assigning them a meaning.
const DOCUMENTED_BITS: u32 = 20;

fn decode(raw: &str) -> Result<(u64, Vec<u32>, Vec<u32>), &'static str> {
    if !name_digits(raw) {
        return Err("invalid");
    }
    let mask = raw.parse::<u64>().map_err(|_| "invalid")?;
    let (documented, unknown) = (0..u64::BITS)
        .filter(|bit| mask & (1u64 << bit) != 0)
        .partition(|bit| *bit < DOCUMENTED_BITS);
    Ok((mask, documented, unknown))
}

fn report(value: Result<&str, &'static str>) -> String {
    let value = value.and_then(decode);
    match value {
        Ok((mask, documented, unknown)) => format!(
            r#"{{"schema_version":1,"kind":"kernel_taint","status":"observed","mask":"{mask}","documented_set_bits":{documented:?},"unmapped_set_bits":{unknown:?}}}"#,
        ),
        Err(status) => {
            format!(r#"{{"schema_version":1,"kind":"kernel_taint","status":"{status}"}}"#,)
        }
    }
}

pub(crate) fn run() -> Result<(), String> {
    let value = bounded_text(Path::new("/proc/sys/kernel/tainted"));
    println!("{}", report(value.as_deref().map_err(|state| *state)));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unmapped_bits_do_not_disappear_and_zero_is_observed() {
        assert_eq!(decode("4609"), Ok((4609, vec![0, 9, 12], vec![])));
        assert_eq!(decode("1048576"), Ok((1048576, vec![], vec![20])));
        assert!(report(Ok("0")).contains(r#""mask":"0""#));
        assert!(report(Err("unavailable")).contains(r#""status":"unavailable""#));
        assert!(!report(Err("unavailable")).contains("mask"));
        for invalid in ["", "-1", "0x1", "18446744073709551616"] {
            assert_eq!(decode(invalid), Err("invalid"));
        }
    }
}
