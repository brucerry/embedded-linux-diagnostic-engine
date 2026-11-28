#!/usr/bin/env python3
"""Validate saved Linux accelerator class registration evidence without opening devices."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

CLASS_LIMIT = 1024
REPORT_LIMIT = 256 * 1024
WITHHELD = ("unavailable", "inaccessible", "invalid", "changed")


def summarize(row, prefix):
    check(type(row) is dict and row.keys() == {"status", "scan_capped", "unresolved_entries",
                                             "registrations"}, "unexpected accelerator class shape")
    status, capped, unresolved, entries = (row[key] for key in (
        "status", "scan_capped", "unresolved_entries", "registrations"))
    check(type(capped) is bool and type(entries) is list, "invalid class scan fields")
    if status in WITHHELD:
        check(not capped and unresolved is None and not entries, "withheld class contains entries")
    else:
        check(status in ("observed", "partial") and type(unresolved) is int
              and 0 <= unresolved <= CLASS_LIMIT and len(entries) + unresolved <= CLASS_LIMIT,
              "invalid scan status or entry count")
        check((status == "partial") == (capped or unresolved > 0), "inconsistent partial scan")
    linked = 0
    previous = ""
    for item in entries:
        check(type(item) is dict and item.keys() == {"name", "parent_status", "pci_function"},
              "unexpected registration fields")
        name, parent, bdf = (item[key] for key in ("name", "parent_status", "pci_function"))
        check(type(name) is str and re.fullmatch(prefix + r"[0-9]{1,10}", name) and previous < name,
              "invalid, duplicate or out-of-order class name")
        check(parent in ("observed", *WITHHELD), "invalid parent observation")
        if bdf is not None:
            check(parent == "observed" and type(bdf) is str and PCI_BDF.fullmatch(bdf),
                  "invalid PCI function or unobserved parent")
            linked += 1
        previous = name
    return {"status": status, "scan_capped": capped, "unresolved_entries": unresolved,
            "registration_count": len(entries), "pci_associated_count": linked}


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= REPORT_LIMIT, "invalid registration report size")
    check(type(expected_sha256) is str and re.fullmatch("[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(doc.keys() == {"schema_version", "kind", "runtime_probe", "drm_render", "compute_accel"}
          and type(doc["schema_version"]) is int and doc["schema_version"] == 1
          and doc["kind"] == "linux_accelerator_interface_registration"
          and doc["runtime_probe"] == "not_performed", "unsupported accelerator registration report")
    return {"schema_version": 1, "kind": "offline_accelerator_registration_check",
            "report_sha256": digest, "runtime_probe": "not_performed", "health": "not_assessed",
            "drm_render": summarize(doc["drm_render"], "renderD"),
            "compute_accel": summarize(doc["compute_accel"], "accel")}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report), args.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Accelerator registration report rejected: {exc}\n")


if __name__ == "__main__":
    main()
