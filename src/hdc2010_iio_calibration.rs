//! Pure conversion for captured Linux hdc2010/hdc2080 IIO attributes.
fn number(raw: &str) -> Result<f64, &'static str> {
    if raw.len() > 64 || !raw.ends_with('\n') || raw[..raw.len() - 1].contains('\n') {
        return Err("expected one complete sysfs line");
    }
    raw.trim()
        .parse::<f64>()
        .ok()
        .filter(|v| v.is_finite())
        .ok_or("invalid numeric attribute")
}
fn sample(raw: &str) -> Result<f64, &'static str> {
    let n = number(raw)?;
    if n.fract() != 0.0 || !(0.0..=65535.0).contains(&n) {
        return Err("invalid 16-bit sensor sample");
    }
    Ok(n)
}
pub(crate) fn convert(
    driver: &str,
    tr: &str,
    ts: &str,
    to: &str,
    hr: &str,
    hs: &str,
) -> Result<(f64, f64), &'static str> {
    if driver != "hdc2010" {
        return Err("unexpected sensor identity");
    }
    let (t_scale, t_offset, h_scale) = (number(ts)?, number(to)?, number(hs)?);
    if (t_scale - 165000.0 / 65536.0).abs() > 1e-5
        || (t_offset + 40000.0 / (165000.0 / 65536.0)).abs() > 1e-5
        || (h_scale - 100000.0 / 65536.0).abs() > 1e-5
    {
        return Err("unexpected driver calibration");
    }
    let tc = (sample(tr)? + t_offset) * t_scale / 1000.0;
    let pct = sample(hr)? * h_scale / 1000.0;
    Ok((tc, pct))
}
#[test]
fn midpoint_and_negative_offset() {
    let vals = |r| {
        convert(
            "hdc2010",
            r,
            "2.517700195\n",
            "-15887.515151\n",
            "32768\n",
            "1.525878906\n",
        )
        .unwrap()
    };
    let (t, h) = vals("32768\n");
    assert!((t - 42.5).abs() < 1e-4 && (h - 50.0).abs() < 1e-4);
    assert!((vals("0\n").0 - (-40.0)).abs() < 1e-4);
}
#[test]
fn refuses_wrong_driver_unit_and_sample() {
    for (driver, raw, scale) in [
        ("unknown", "1\n", "2.517700195\n"),
        ("hdc2010", "65536\n", "2.517700195\n"),
        ("hdc2010", "1\n", "0.002517700\n"),
        ("hdc2010", "NaN\n", "2.517700195\n"),
    ] {
        assert!(convert(
            driver,
            raw,
            scale,
            "-15887.515151\n",
            "32768\n",
            "1.525878906\n"
        )
        .is_err());
    }
}

#[test]
fn decimal_report_bounds_match_16_bit_sensor_conversion() {
    let both = |raw| {
        let (t, h) = convert(
            "hdc2010",
            raw,
            "2.517700195\n",
            "-15887.515151\n",
            raw,
            "1.525878906\n",
        )
        .unwrap();
        format!("{t:.2}/{h:.2}")
    };
    assert_eq!(both("0\n"), "-40.00/0.00");
    assert_eq!(both("65535\n"), "125.00/100.00");
}
