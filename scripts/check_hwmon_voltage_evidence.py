#!/usr/bin/env python3
"""Verify selected signed-millivolt hwmon evidence without reading sysfs."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_hwmon_temperature_evidence import SENSOR, STATES


def valid_selection(sensor, channel):
    return (type(sensor) is str and 6 <= len(sensor) <= 12 and SENSOR.fullmatch(sensor)
            and type(channel) is int and 0 <= channel <= 32)


def verify(raw, sensor, channel, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid hwmon voltage report size")
    check(valid_selection(sensor, channel), "invalid selected voltage sensor or channel")
    sha = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and sha == expected_sha256, "report differs from selected SHA-256")
    d = parse(raw)
    check(type(d) is dict and type(d.get("schema_version")) is int and d["schema_version"] == 1
          and d.get("kind") == "hwmon_voltage", "unsupported hwmon voltage schema")
    check(d.get("sensor") == sensor and type(d.get("channel")) is int and d["channel"] == channel,
          "voltage report differs from selected sensor or channel")
    status = d.get("status")
    check(type(status) is str and status in STATES, "invalid voltage status")
    fields = {"schema_version", "kind", "sensor", "channel", "status"}
    value = None
    if status == "observed":
        fields |= {"unit", "raw_value"}
        value = d.get("raw_value")
        check(d.get("unit") == "millivolt" and type(value) is str
              and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value)
              and -(1 << 63) <= int(value) < 1 << 63, "invalid signed millivolt value")
    check(d.keys() == fields, "inconsistent voltage observation fields")
    return {"kind": "offline_hwmon_voltage_check", "schema_version": 1,
            "sensor": sensor, "channel": channel, "status": status, "unit": "millivolt",
            "raw_value": value, "report_sha256": sha, "rail_health": "not_assessed",
            "hardware_identity": "not_verified", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--sensor", required=True)
    cli.add_argument("--channel", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.sensor, args.channel, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Hwmon voltage report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
