#!/usr/bin/env python3
"""Validate stored labels for an independently selected kernel module."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

WITHHELD = ("unavailable", "inaccessible", "invalid")
LABELS = {"version": r"[ -~]{1,128}", "source_checksum": r"[0-9A-Fa-f]{1,128}"}


def verify(raw, module, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid module report size")
    check(type(module) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", module),
          "invalid module selector")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    report = parse(raw)
    check(type(report.get("schema_version")) is int and report["schema_version"] == 1
          and report.get("kind") == "kernel_module_labels" and report.get("module") == module,
          "unsupported report or different module")
    state = report.get("status")
    base = {"schema_version", "kind", "module", "status"}
    check(type(state) is str and state in ("observed", "changed", *WITHHELD), "invalid module state")
    fields = {}
    if state == "observed":
        check(report.keys() == base | LABELS.keys(), "unexpected module report fields")
        for name, pattern in LABELS.items():
            row = report[name]
            check(type(row) is dict and type(row.get("status")) is str, "invalid module label")
            if row["status"] == "observed":
                value = row.get("value")
                check(row.keys() == {"status", "value"} and type(value) is str
                      and value == value.strip() and re.fullmatch(pattern, value),
                      "invalid observed module label")
            else:
                check(row.keys() == {"status"} and row["status"] in WITHHELD,
                      "invalid withheld module label")
            fields[name] = row
    else:
        check(report.keys() == base, "unobserved module cannot contain labels")
    return {"schema_version": 1, "kind": "offline_kernel_module_check", "module": module,
            "status": state, "fields": fields, "report_sha256": digest, "device_sampled": False,
            "module_binary_identity": "not_verified", "device_firmware": "not_assessed"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--module", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.module, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Module report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
