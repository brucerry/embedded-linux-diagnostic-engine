#!/usr/bin/env python3
"""Validate saved passive PCIe SR-IOV counts for one selected function."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

MAX_REPORT = 8192
WITHHELD = ("unavailable", "inaccessible", "invalid")
COUNTS = ("kernel_vf_limit", "enabled_vfs")


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded PCIe evidence")
    check(type(device) is str and PCI_BDF.fullmatch(device), "expected a canonical PCIe BDF")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(type(report.get("schema_version")) is int and report["schema_version"] == 1
          and report.get("kind") == "pcie_sriov" and report.get("device") == device,
          "unsupported or differently selected SR-IOV report")
    base = {"schema_version", "kind", "device", "status"}
    status = report.get("status")
    check(type(status) is str and status in ("observed", "changed", *WITHHELD),
          "invalid device status")
    counts = {}
    if status == "observed":
        check(report.keys() == base | {"sample_relation", *COUNTS}
              and report["sample_relation"] == "separate_reads",
              "invalid separately sampled count fields")
        for key in COUNTS:
            row = report[key]
            check(type(row) is dict and type(row.get("status")) is str, "invalid count observation")
            if row["status"] == "observed":
                value = row.get("value")
                check(row.keys() == {"status", "value"} and type(value) is int
                      and 0 <= value <= 65535, "invalid virtual-function count")
            else:
                check(row.keys() == {"status"} and row["status"] in WITHHELD,
                      "invalid withheld count")
            counts[key] = row
    else:
        check(report.keys() == base, "unexpected counts for an unobserved device")
    return {"schema_version": 1, "kind": "offline_pcie_sriov_check", "device": device,
            "status": status, "counts": counts,
            "sample_relation": "separate_reads" if counts else "not_observed",
            "report_sha256": digest, "digest_selection": "matched",
            "hardware_identity": "not_verified", "vf_state_changed": False,
            "isolation": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=MAX_REPORT),
                        args.device, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"PCIe SR-IOV evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
