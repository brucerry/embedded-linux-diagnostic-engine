#!/usr/bin/env python3
"""Verify a saved PCIe ASPM policy snapshot without accessing the kernel."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

MAX_BYTES = 2048
VALUES = ("default", "performance", "powersave", "powersupersave")
UNOBSERVED = ("unavailable", "inaccessible", "invalid")


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "expected a bounded ASPM report")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "scope", "policy", "link_state", "power", "execution"},
          "unexpected ASPM report fields")
    check(type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "pcie_aspm_policy" and report["scope"] == "global_sysfs_setting_only"
          and report["link_state"] == "not_assessed" and report["power"] == "not_assessed"
          and report["execution"] == "none", "invalid ASPM report contract")
    policy = report["policy"]
    check(type(policy) is dict, "invalid ASPM policy field")
    status = policy.get("status")
    value = policy.get("value")
    if status == "observed":
        check(policy.keys() == {"status", "value"} and value in VALUES, "invalid observed ASPM policy")
    else:
        check(policy.keys() == {"status"} and status in UNOBSERVED, "invalid withheld ASPM policy")
    return {"schema_version": 1, "kind": "offline_pcie_aspm_policy_check", "status": status,
            "value": value, "report_sha256": digest, "link_state": "not_assessed",
            "power": "not_assessed", "execution": "none"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report, max_bytes=MAX_BYTES), args.expected_sha256),
                         sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"ASPM policy report rejected: {exc}\n")


if __name__ == "__main__":
    main()
