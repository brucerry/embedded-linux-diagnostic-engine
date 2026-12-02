#!/usr/bin/env python3
"""Validate saved PCI runtime-PM evidence for an explicitly selected function."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

MAX_REPORT = 8192
WITHHELD = ("unavailable", "inaccessible", "invalid")
STATES = ("active", "suspended", "suspending", "resuming", "unsupported", "error")
FIELDS = ("runtime_status", "runtime_active_time", "runtime_suspended_time")


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded PCIe evidence")
    check(type(device) is str and PCI_BDF.fullmatch(device), "expected a canonical PCIe BDF")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    evidence = parse(raw)
    check(type(evidence.get("schema_version")) is int and evidence["schema_version"] == 1
          and evidence.get("kind") == "pcie_runtime_pm" and evidence.get("device") == device,
          "unsupported or differently selected runtime-PM report")
    status = evidence.get("status")
    check(type(status) is str and status in ("observed", "changed", *WITHHELD), "invalid device status")
    base = {"schema_version", "kind", "device", "status"}
    fields = {}
    if status == "observed":
        check(evidence.keys() == base | {"counter_unit", "sample_relation", *FIELDS}
              and evidence["counter_unit"] == "milliseconds"
              and evidence["sample_relation"] == "separate_reads", "invalid runtime-PM fields")
        for key in FIELDS:
            row = evidence[key]
            check(type(row) is dict and type(row.get("status")) is str, "invalid field observation")
            if row["status"] == "observed":
                value = row.get("value")
                check(row.keys() == {"status", "value"} and type(value) is str, "invalid field value")
                if key == "runtime_status":
                    check(value in STATES, "unsupported kernel runtime-PM label")
                else:
                    check(re.fullmatch(r"0|[1-9][0-9]{0,19}", value) and int(value) <= (1 << 64) - 1,
                          "invalid runtime-PM counter")
            else:
                check(row.keys() == {"status"} and row["status"] in WITHHELD, "invalid withheld field")
            fields[key] = row
    else:
        check(evidence.keys() == base, "unexpected values for an unobserved device")
    return {"schema_version": 1, "kind": "offline_pcie_runtime_pm_check", "device": device,
            "status": status, "fields": fields, "counter_unit": "milliseconds",
            "sample_relation": "separate_reads" if fields else "not_observed",
            "report_sha256": digest, "digest_selection": "matched", "device_sampled": False,
            "physical_power_state": "not_assessed", "energy": "not_assessed",
            "hardware_identity": "not_verified"}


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
        cli.exit(1, f"PCIe runtime-PM evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
