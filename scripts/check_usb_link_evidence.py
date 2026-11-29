#!/usr/bin/env python3
"""Check saved kernel-reported USB device speed without accessing the device."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded


def valid_device(value):
    if type(value) is not str or len(value) > 48 or not re.fullmatch(
            r"[1-9][0-9]{0,4}-[1-9][0-9]{0,4}(?:\.[1-9][0-9]{0,4})*", value):
        return False
    return all(int(x) <= 65535 for x in re.split(r"[-.]", value))


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid report size")
    check(valid_device(device), "expected one literal USB topology device")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc) is dict and type(doc.get("schema_version")) is int
          and doc["schema_version"] == 1 and doc.get("kind") == "usb_device_link"
          and doc.get("scope") == "kernel_reported_speed_only" and doc.get("device") == device,
          "unexpected report or device")
    status = doc.get("status")
    base = {"schema_version", "kind", "device", "scope", "status"}
    receipt = {"schema_version": 1, "kind": "offline_usb_link_check", "device": device,
               "status": status, "report_sha256": digest, "throughput_measured": False,
               "physical_identity_verified": False}
    if status != "observed":
        check(doc.keys() == base and status in ("unavailable", "inaccessible", "invalid", "changed"),
              "invalid withheld USB link")
        return receipt
    check(doc.keys() == base | {"speed_mbps", "throughput_measured"}
          and doc["throughput_measured"] is False, "invalid USB link fields or throughput claim")
    speed = doc["speed_mbps"]
    check(type(speed) is str and 0 < len(speed) <= 16 and
          re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", speed), "invalid USB link speed")
    receipt["speed_mbps"] = speed
    return receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.report), args.device, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"USB link report rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
