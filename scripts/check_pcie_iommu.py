#!/usr/bin/env python3
"""Validate the exact saved report for one kernel PCI IOMMU group."""
import argparse
import hashlib
import json

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

LIMIT = 32 * 1024
MAX_MEMBERS = 1024


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid IOMMU report size")
    check(type(device) is str and PCI_BDF.fullmatch(device), "invalid PCI selection")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256,
          "IOMMU report differs from selected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "device", "scope", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_pci_iommu_membership"
          and report["scope"] == "one_kernel_group" and report["device"] == device,
          "IOMMU report differs from selected device or scope")
    result = report["result"]
    check(type(result) is dict, "invalid IOMMU result")
    if result.get("status") == "observed":
        check(result.keys() == {"status", "group", "pci_members", "other_members"}
              and type(result["group"]) is int and 0 <= result["group"] < (1 << 32)
              and type(result["pci_members"]) is list
              and type(result["other_members"]) is int and 0 <= result["other_members"] <= MAX_MEMBERS
              and 1 <= len(result["pci_members"]) <= MAX_MEMBERS - result["other_members"],
              "invalid IOMMU group census")
        previous = ""
        for member in result["pci_members"]:
            check(type(member) is str and PCI_BDF.fullmatch(member) and previous < member,
                  "invalid or unsorted IOMMU member")
            previous = member
        check(device in result["pci_members"], "selected PCI function is missing from its group")
    else:
        check(result.keys() == {"status"} and result.get("status") in
              ("unavailable", "inaccessible", "invalid", "changed", "limit_exceeded"),
              "invalid withheld IOMMU result")
    return {"schema_version": 1, "kind": "offline_pcie_iommu_check", "device": device,
            "report_sha256": digest, "result": result, "hardware_identity": "not_verified",
            "dma_isolation": "not_assessed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        receipt = verify(read_bounded(args.report, max_bytes=LIMIT), args.device, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"IOMMU evidence rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
