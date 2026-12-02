#!/usr/bin/env python3
"""Verify a saved live driver-label report without querying an interface."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
IFNAME = re.compile(r"[A-Za-z0-9_.-]{1,15}")
BDF = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]")
FIELDS = ("driver", "driver_version", "firmware_label", "pci_bdf")


def verify(raw, interface, expected_sha256):
    check(type(interface) is str and IFNAME.fullmatch(interface) and interface not in (".", ".."),
          "expected a selected Linux interface")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid saved driver report size")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected independent lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "driver report differs from selected bytes")
    row = parse(raw)
    base = {"schema_version", "kind", "interface", "scope", "state_change", "status"}
    status = row.get("status")
    observed = status == "observed"
    check(row.keys() == base | (set(FIELDS) if observed else set()), "invalid driver report fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "linux_network_driver_info" and row["interface"] == interface
          and row["scope"] == "driver_reported_labels_only" and row["state_change"] == "none",
          "unsupported or differently selected driver report")
    check(observed or status in ("unavailable", "inaccessible", "unsupported", "changed", "invalid"),
          "invalid driver report status")
    result = {"status": status}
    for key in FIELDS if observed else ():
        field = row[key]
        check(type(field) is dict, "invalid driver field")
        if field.get("status") == "observed":
            label = field.get("value")
            check(field.keys() == {"status", "value"} and type(label) is str, "invalid driver label")
            if key == "pci_bdf":
                check(BDF.fullmatch(label), "expected canonical PCI address")
            else:
                check(0 < len(label) <= 31 and label == label.strip() and label.lower() != "n/a"
                      and all(" " <= ch <= "~" for ch in label), "invalid driver-reported label")
        else:
            statuses = ("unavailable", "invalid", "not_pcie_bdf") if key == "pci_bdf" else ("unavailable", "invalid")
            check(field.keys() == {"status"} and field["status"] in statuses, "invalid withheld driver field")
        result[key] = field
    return {"schema_version": 1, "kind": "offline_network_driver_live_check", "interface": interface,
            "report_sha256": digest, "scope": row["scope"], "state_change": "none", "host_sampled": False,
            "hardware_health": "not_assessed", "result": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.interface, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Driver report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
