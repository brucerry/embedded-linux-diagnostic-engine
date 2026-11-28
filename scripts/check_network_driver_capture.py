#!/usr/bin/env python3
"""Compare a saved Engine driver-label report with independently selected raw bytes."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded


# Rust str::trim uses Unicode White_Space; Python's default strip also
# removes ASCII file/group/record/unit separators, which Rust rejects.
RUST_WHITESPACE = "\x09\x0a\x0b\x0c\x0d \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


def label(raw, bus=False):
    if b"\0" not in raw:
        return {"status": "invalid"}
    try:
        value = raw.split(b"\0", 1)[0].decode("utf-8").strip(RUST_WHITESPACE)
    except UnicodeDecodeError:
        return {"status": "invalid"}
    if not all(32 <= ord(c) <= 126 for c in value):
        return {"status": "invalid"}
    if not value or value.lower() == "n/a":
        return {"status": "unavailable"}
    if bus:
        if not re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[01][0-9a-fA-F]\.[0-7]", value):
            return {"status": "not_pcie_bdf"}
        value = value.lower()
    return {"status": "observed", "value": value}


def verify(raw, report, expected_sha256):
    check(type(raw) is bytes and len(raw) == 196 and raw[:4] == b"\x03\0\0\0",
          "expected one little-endian ETHTOOL_GDRVINFO capture")
    check(type(report) is bytes and 0 < len(report) <= 4096, "invalid driver report size")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase raw SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "capture differs from independently selected bytes")
    saved = parse(report)
    expected = {"schema_version": 1, "kind": "offline_network_driver_info",
                "status": "decoded", "device_sampled": False,
                "driver": label(raw[4:36]), "driver_version": label(raw[36:68]),
                "firmware_label": label(raw[68:100]), "pci_bdf": label(raw[100:132], bus=True)}
    check(type(saved.get("schema_version")) is int and saved.get("device_sampled") is False
          and saved == expected, "decode differs from selected capture")
    return {"schema_version": 1, "kind": "offline_network_driver_info_check",
            "capture_sha256": digest, "report_sha256": hashlib.sha256(report).hexdigest(),
            "decoded_fields_match": True, "capture_provenance": "not_verified",
            "device_sampled": False, "hardware_health": "not_assessed"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capture", required=True)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.capture), read_bounded(args.report), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Driver capture rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
