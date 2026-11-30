//! Decode a supplied HDC2010 one-shot capture without any hardware or file I/O.
pub(crate) fn decode(text: &str) -> Result<String, String> {
    if text.len() != 26 || !text.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err("expected exactly 26 hexadecimal characters (13 capture bytes)".into());
    }

    let mut bytes = [0u8; 13];
    for (index, byte) in bytes.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&text[index * 2..index * 2 + 2], 16)
            .map_err(|_| "invalid hexadecimal capture byte")?;
    }
    let [manufacturer_lo, manufacturer_hi, device_lo, device_hi, config_before, measurement_before, ready, temperature_lo, temperature_hi, humidity_lo, humidity_hi, config_after, measurement_after] =
        bytes;

    if [manufacturer_lo, manufacturer_hi, device_lo, device_hi] != [0x49, 0x54, 0xd0, 0x07] {
        return Err("HDC2010 identity bytes do not match".into());
    }
    if [
        config_before,
        measurement_before,
        config_after,
        measurement_after,
    ] != [0; 4]
    {
        return Err("expected default configuration before and after the one-shot capture".into());
    }
    if ready & 0x80 == 0 {
        return Err("capture does not have the data-ready bit set".into());
    }

    let temperature_raw = u16::from_le_bytes([temperature_lo, temperature_hi]);
    let humidity_raw = u16::from_le_bytes([humidity_lo, humidity_hi]);
    let temperature = f64::from(temperature_raw) * 165.0 / 65_536.0 - 40.0;
    let humidity = f64::from(humidity_raw) * 100.0 / 65_536.0;
    Ok(format!(
        concat!(
            r#"{{"schema_version":1,"kind":"hdc2010_capture","source":"provided_hex","#,
            r#""capture_provenance":"not_verified","live_query":"not_performed","status":"decoded","#,
            r#""temperature_raw":{temperature_raw},"humidity_raw":{humidity_raw},"#,
            r#""temperature_c":{temperature:.2},"relative_humidity_pct":{humidity:.2}}}"#
        ),
        temperature_raw = temperature_raw,
        humidity_raw = humidity_raw,
        temperature = temperature,
        humidity = humidity,
    ))
}
