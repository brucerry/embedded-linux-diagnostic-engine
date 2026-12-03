#!/usr/bin/env python3
"""Verify a saved Linux IPMI registration report without contacting a BMC."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
LABEL = re.compile(r"ipmi(?:0|[1-9][0-9]{0,9})")
WITHHELD = ("unavailable", "inaccessible", "invalid", "changed", "limit_exceeded")
FIELDS = {"schema_version", "kind", "scope", "status", "interface_labels",
          "bmc_health", "device_opened", "commands_sent"}


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded IPMI report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == FIELDS, "invalid IPMI report fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "ipmi_class_inventory"
          and row["scope"] == "sysfs_class_registrations_only"
          and row["bmc_health"] == "not_assessed"
          and row["device_opened"] is False and row["commands_sent"] is False,
          "unsupported IPMI report scope or schema")
    status, labels = row["status"], row["interface_labels"]
    if status == "observed":
        check(type(labels) is list and len(labels) <= 128, "invalid IPMI label list")
        previous = -1
        for label in labels:
            check(type(label) is str and LABEL.fullmatch(label), "invalid IPMI interface label")
            number = int(label[4:])
            check(previous < number <= 2147483647, "invalid IPMI interface order or index")
            previous = number
    else:
        check(status in WITHHELD and labels is None, "invalid withheld IPMI observation")
    return {"schema_version": 1, "kind": "offline_ipmi_inventory_check",
            "report_sha256": digest, "scope": row["scope"], "host_sampled": False,
            "bmc_health": "not_assessed", "device_opened": False, "commands_sent": False,
            "result": {"status": status, "interface_labels": labels}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        output = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"IPMI report rejected: {exc}\n")
    print(json.dumps(output, sort_keys=True))


if __name__ == "__main__":
    main()
