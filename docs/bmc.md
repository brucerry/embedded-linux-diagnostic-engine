# Offline BMC evidence

For a saved, locally authorized Redfish ComputerSystem JSON response:

```sh
python3 -B scripts/check_redfish_system_capture.py --capture system.json --system-id node-1
```

Replace the sample ID with the known system ID. The checker summarizes
`PowerState`, `Status.Health`, and `Status.HealthRollup` separately. Missing or
null properties are unavailable; unsupported values are not guessed.
`--expected-sha256` optionally checks the exact saved bytes against an
independent digest.

This host-side utility makes no requests and follows no links or actions.
The system ID is a selection check, not a physical identity or freshness
claim. It never exports OEM data, asset serials, or action endpoints in the
decoded output. A reported health value is not an independent machine
health verdict. No BMC or hardware is qualified by the synthetic fixture.

[DMTF ComputerSystem schema](https://redfish.dmtf.org/schemas/v1/ComputerSystem.v1_22_0.json) ·
[DMTF resource properties](https://redfish.dmtf.org/schemas/v1/Resource.json)

## Saved temperature sensor

For an already saved Redfish `Sensor` response:

```sh
python3 -B scripts/check_redfish_temperature_capture.py --capture inlet.json --sensor-id inlet
```

The checker reports an exact decimal Celsius reading only when
`ReadingType` is `Temperature` and `ReadingUnits` is `Cel`. It keeps an
observed zero distinct from missing data or an unsupported unit. It does
not fetch a sensor, follow links, export OEM data, or assess cooling health.
Provide `--expected-sha256` from an independent capture record when available.

[DMTF Redfish data model](https://redfish.dmtf.org/schemas/v1/DSP0268_2025.3.pdf)

## Saved rotational-speed sensor

```sh
python3 -B scripts/check_redfish_rotational_capture.py --capture fan.json --sensor-id fan1
```

For a saved Redfish `Sensor`, this returns RPM only for the `Rotational`
reading type and either documented RPM spelling, `{rev}/min` or `RPM`.
Percent and radians per second stay unsupported, not converted. Zero RPM
is not a cooling verdict. The sensor ID and optional digest select a saved
record, not a live fan or its physical identity. No control is performed.

## Saved power sensor

```sh
python3 -B scripts/check_redfish_power_capture.py --capture power-sensor.json \
  --sensor-id psu1 --expected-sha256 "$CAPTURE_SHA256"
```

For a saved [Redfish Sensor](https://redfish.dmtf.org/schemas/v1/Sensor.v1_11_0.json)
response, this accepts only `Power` with unit `W`. It preserves decimal,
zero, and signed observations exactly as reported and keeps missing or
unsupported values separate. It does not infer load direction, sensor
identity, freshness, supply health, or energy use, and never contacts the
BMC. Verification used synthetic captures only.

## Saved power-supply metrics

If the saved JSON is a
[Redfish PowerSupplyMetrics resource](https://redfish.dmtf.org/schemas/v1/PowerSupplyMetrics.v1_2_0.json)
rather than a Sensor, read its input and output watt excerpts separately:

```sh
python3 -B scripts/check_redfish_psu_metrics.py --capture psu-metrics.json \
  --metrics-id metrics --expected-sha256 "$CAPTURE_SHA256"
```

Select the expected resource ID and the previously recorded capture digest.
This does not follow sensor links, assume simultaneous measurements, compute
efficiency, or authenticate the physical supply.

## Saved voltage or current sensor

```sh
python3 -B scripts/check_redfish_electrical_capture.py --capture rail.json \
  --sensor-id rail1 --quantity voltage --expected-sha256 "$CAPTURE_SHA256"
```

Use `--quantity current` for a current sensor. The
[DMTF Sensor schema](https://redfish.dmtf.org/schemas/v1/Sensor.v1_11_0.json)
uses `Voltage` with `V`, and `Current` with `A`. The checker preserves exact
decimal and zero values. It does not convert other units, infer power or
electrical health, attribute the capture to physical hardware, or contact a BMC.

For consumers of schema version 1, `capture_sha256` identifies the decoded
bytes. `digest_selection: matched` means those bytes matched the separately
supplied digest; `unbound` means no expected digest was supplied. Neither
value authenticates the source or proves the capture is recent.

The `reading.status` is `reported`, `unavailable`, `invalid`, or
`unsupported_type_or_unit`. Only `reported` includes a value, encoded as a
decimal string under `value_volts` or `value_amperes`. Consumers must not
interpret an absent value as zero or `reported` as a hardware-health verdict.
The decode excludes arbitrary OEM data and does not perform any live action.

The synthetic [voltage fixture](../tests/fixtures/redfish-electrical/sensor.json)
has a [reported value](../tests/fixtures/redfish-electrical/expected.json).
The synthetic [current fixture](../tests/fixtures/redfish-electrical/sensor-unavailable.json)
has [no measurement](../tests/fixtures/redfish-electrical/expected-unavailable.json).
These examples exercise the saved decoder; they are not measurements from a BMC.

## Compare two saved electrical readings

Use the captured Sensor JSON, not the decoded receipt. Independently retain
the SHA-256 of each selected capture and specify the same logical sensor ID
and quantity for both:

```sh
python3 -B scripts/compare_redfish_electrical.py \
  --before rail-before.json --before-sha256 "$before_sha256" \
  --after rail-after.json --after-sha256 "$after_sha256" \
  --sensor-id rail1 --quantity current
```

Use `voltage` for readings in volts. The result uses exact decimal strings
and reports a difference only if both readings have the requested type and
unit. Missing, invalid, or unsupported readings remain distinct from zero.
Matching IDs do not prove the two files are from the same physical sensor.
The command does not establish capture order, assess health, contact a BMC,
or execute Redfish actions.

For a schema-version-1 example, see the synthetic [before capture](../tests/fixtures/redfish-electrical/sensor.json),
[after capture](../tests/fixtures/redfish-electrical/sensor-after.json), and
[comparison receipt](../tests/fixtures/redfish-electrical/expected-comparison.json).
The receipt keeps both input hashes and independently tagged reading states.
Only `result.status: compared` contains a signed decimal-string delta and an
explicit unit (`V` or `A`). These are fixture values, not measured BMC data.

## Check for local Linux IPMI registrations

```sh
eld-engine inventory ipmi
```

This reads only canonical entry labels from Linux's IPMI device-interface class.
An unavailable class is distinct from an observed empty class. The command
does not open a device node, follow class links, load drivers, send a management
request, or establish that a physical BMC exists or is healthy. The report is
separate from saved Redfish sensor reports. See the [Linux IPMI driver
documentation](https://docs.kernel.org/driver-api/ipmi.html) and
[kernel class implementation](https://github.com/torvalds/linux/blob/master/drivers/char/ipmi/ipmi_devintf.c).

To validate a saved report offline, pass the SHA-256 from the trusted capture
record (not a digest calculated from a file you have not yet verified):

```sh
python3 scripts/check_ipmi_inventory.py --report ipmi.json --expected-sha256 "$REPORT_SHA256"
```

The verifier preserves the distinction between unavailable, observed empty,
and observed labels. A valid receipt does not prove BMC health or authenticate
where or when the report was captured.

The bring-up planner can preview this read with `--ipmi-inventory` and an
independently selected `--capabilities-sha256`. It emits a fixed command only
when the saved capabilities advertise the exact passive contract; it does not
execute the command or infer that a BMC is available.
