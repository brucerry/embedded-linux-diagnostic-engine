#!/usr/bin/env python3
"""Verify saved PCI reset-method labels offline, without assessing reset safety."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

MAX_REPORT = 8192
WITHHELD = ("unavailable", "inaccessible", "invalid")
NAME = re.compile("[a-z][a-z0-9_]{0,31}")


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded PCIe evidence")
    check(type(device) is str and PCI_BDF.fullmatch(device), "expected a canonical PCIe BDF")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(type(report.get("schema_version")) is int and report["schema_version"] == 1
          and report.get("kind") == "pcie_reset_methods" and report.get("device") == device
          and report.get("execution") == "none", "unsupported or differently selected PCIe report")
    base = {"schema_version", "kind", "device", "status", "execution"}
    status = report.get("status")
    check(type(status) is str and status in ("observed", "changed", *WITHHELD), "invalid device status")
    method_status, labels = "not_observed", None
    if status == "observed":
        check(report.keys() == base | {"reset_methods", "reset_effect"}
              and report["reset_effect"] == "not_assessed", "invalid reset-method report fields")
        methods = report["reset_methods"]
        check(type(methods) is dict and type(methods.get("status")) is str, "invalid method observation")
        method_status = methods["status"]
        if method_status == "observed":
            values = methods.get("ordered_labels")
            check(methods.keys() == {"status", "ordered_labels"} and type(values) is list and len(values) <= 16
                  and all(type(x) is str and NAME.fullmatch(x) for x in values)
                  and len(set(values)) == len(values), "invalid ordered reset methods")
            labels = values
        else:
            check(methods.keys() == {"status"} and method_status in WITHHELD, "invalid withheld labels")
    else:
        check(report.keys() == base, "unexpected fields for an unobserved function")
    return {"schema_version": 1, "kind": "offline_pcie_reset_methods_check", "device": device,
            "status": status, "methods_status": method_status, "ordered_labels": labels,
            "report_sha256": digest, "device_sampled": False, "execution": "none",
            "reset_safety": "not_assessed", "hardware_identity": "not_verified"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--expected-sha256", required=True)
    a = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(a.report, max_bytes=MAX_REPORT),
                                a.device, a.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"PCIe reset-method labels rejected: {exc}\n")


if __name__ == "__main__":
    main()
