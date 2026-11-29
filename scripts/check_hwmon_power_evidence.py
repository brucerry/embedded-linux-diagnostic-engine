#!/usr/bin/env python3
"""Verify a saved instantaneous hwmon power report for a selected channel."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_hwmon_temperature_evidence import SENSOR, STATES


def verify(raw, sensor, channel, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid hwmon power report bytes")
    check(type(sensor) is str and SENSOR.fullmatch(sensor), "invalid expected sensor")
    check(type(channel) is int and 1 <= channel <= 32, "invalid expected channel")
    sha = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and sha == expected_sha256, "report differs from expected SHA-256")
    d = parse(raw)
    check(type(d.get("schema_version")) is int and d["schema_version"] == 1
          and d.get("kind") == "hwmon_power", "unsupported hwmon power schema")
    check(d.get("sensor") == sensor and type(d.get("channel")) is int and d["channel"] == channel,
          "report does not match the selected sensor and channel")
    status = d.get("status")
    check(status in STATES, "invalid sensor state")
    keys = {"schema_version", "kind", "sensor", "channel", "status"}
    value = None
    if status == "observed":
        keys |= {"raw_value", "unit"}
        value = d.get("raw_value")
        check(d.get("unit") == "microwatt" and type(value) is str
              and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", value)
              and -(1 << 63) <= int(value) < 1 << 63, "invalid power reading")
    check(d.keys() == keys, "inconsistent hwmon power fields")
    return {"schema_version": 1, "kind": "offline_hwmon_power_check",
            "sensor": sensor, "channel": channel, "status": status, "raw_value": value,
            "unit": "microwatt", "report_sha256": sha,
            "hardware_identity": "not_verified", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--sensor", required=True)
    cli.add_argument("--channel", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    a = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(a.report), a.sensor, a.channel, a.expected_sha256),
                         sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Hwmon power report rejected: {exc}\n")


if __name__ == "__main__":
    main()
