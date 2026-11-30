#!/usr/bin/env python3
"""Check a saved Engine IIO report. No sysfs access, resampling or hardware attestation."""
import argparse
from decimal import Decimal
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid IIO report bytes")
    check(type(device) is str and re.fullmatch(r"iio:device(0|[1-9][0-9]{0,9})", device)
          and int(device[10:]) <= 2**32 - 1, "invalid selected IIO device")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    actual = hashlib.sha256(raw).hexdigest()
    check(actual == expected_sha256, "IIO report differs from selected SHA-256")
    r = parse(raw)
    identity = dict(schema_version=1, kind="iio_humidity_temperature", source="linux_iio_sysfs",
                    device=device, driver_family="hdc2010", physical_part_verified=False,
                    sample_relation="separate_reads")
    check(r.keys() == identity.keys() | {"temperature_c", "relative_humidity_pct"}
          and all(type(r[k]) is type(value) and r[k] == value for k, value in identity.items()),
          "unexpected IIO selector, schema, or source claims")
    def reading(key, low, high):
        value = r[key]
        check(type(value) is Decimal and value.is_finite() and
              value.as_tuple().exponent == -2 and low <= value <= high,
              f"invalid {key} value")
        return format(value, ".2f")
    return {"schema_version": 1, "kind": "offline_iio_humidity_temperature_check",
            "device": device, "source_label": r["source"], "driver_family": r["driver_family"],
            "sample_relation": "separate_reads", "physical_part_verified": False,
            "temperature_c": reading("temperature_c", -40, 125),
            "relative_humidity_pct": reading("relative_humidity_pct", 0, 100),
            "device_sampled": False, "hardware_authenticity": "not_verified",
            "report_sha256": actual, "digest_selection": "matched"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--expected-sha256", required=True)
    a = p.parse_args()
    try:
        v = verify(read_bounded(a.report, max_bytes=4096), a.device, a.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(1, f"IIO report rejected: {exc}\n")
    print(json.dumps(v, sort_keys=True))


if __name__ == "__main__":
    main()
