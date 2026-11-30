#!/usr/bin/env python3
"""Check a saved two-sample USB link report without opening the device."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_usb_link_evidence import valid_device

LIMIT = 4096
STATES = {"unavailable", "inaccessible", "invalid", "changed",
          "registration_changed_or_unavailable"}
BASE = {"schema_version", "kind", "device", "requested_wait_ms", "throughput_measured", "status"}


def verify(raw, device, sample_ms, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid USB report size")
    check(valid_device(device) and type(sample_ms) is int and 1 <= sample_ms <= 2000,
          "invalid selected USB device or wait")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256) and
          hashlib.sha256(raw).hexdigest() == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc) is dict and type(doc.get("schema_version")) is int and
          doc["schema_version"] == 1 and doc.get("kind") == "usb_device_link_window" and
          doc.get("device") == device and type(doc.get("requested_wait_ms")) is int and
          doc["requested_wait_ms"] == sample_ms and doc.get("throughput_measured") is False,
          "unexpected USB window identity or scope")
    result = {"schema_version": 1, "kind": "offline_usb_link_window_check",
              "device": device, "requested_wait_ms": sample_ms,
              "report_sha256": expected_sha256, "status": doc.get("status"),
              "throughput_measured": False, "physical_identity_verified": False}
    if doc.get("status") == "not_comparable":
        reason = doc.get("reason")
        check(doc.keys() == BASE | {"reason"} and type(reason) is str and reason in STATES,
              "invalid USB refusal or unexpected speeds")
        result["reason"] = reason
        return result
    check(doc.get("status") == "observed" and
          doc.keys() == BASE | {"continuity", "before_mbps", "after_mbps"} and
          doc["continuity"] == "same_observed_sysfs_registration", "invalid observed USB window")
    for key in ("before_mbps", "after_mbps"):
        value = doc[key]
        check(type(value) is str and 0 < len(value) <= 16 and
              re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value), "invalid kernel-reported speed")
        result[key] = value
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--sample-ms", type=int, required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.report, max_bytes=LIMIT), args.device, args.sample_ms,
                         args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"USB link-window report rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
