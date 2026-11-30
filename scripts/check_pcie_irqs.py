#!/usr/bin/env python3
"""Validate saved interrupt labels for one PCI function without contacting hardware."""
import argparse
import hashlib
import json

from check_hub_evidence import PCI_BDF, check, parse, read_bounded
from check_irq_affinity import MAX_IRQ

LIMIT = 48 * 1024
WITHHELD = ("unavailable", "inaccessible", "invalid")


def valid_irq(n):
    return type(n) is int and 1 <= n <= MAX_IRQ


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid PCI IRQ report size")
    check(type(device) is str and PCI_BDF.fullmatch(device), "invalid selected PCI function")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256, "PCI IRQ report differs from selected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "device", "scope", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_pci_irq_labels" and report["scope"] == "explicit_pci_function_only"
          and report["device"] == device, "invalid PCI IRQ selection or scope")
    result = report["result"]
    check(type(result) is dict, "invalid PCI IRQ result")
    status = result.get("status")
    if status == "observed":
        check(result.keys() == {"status", "kernel_irq_label", "msi_vectors"}, "invalid PCI IRQ fields")
        label, vectors = result["kernel_irq_label"], result["msi_vectors"]
        check(type(label) is dict and type(vectors) is dict, "invalid PCI IRQ observation")
        if label.get("status") == "observed":
            check(label.keys() == {"status", "irq"} and valid_irq(label["irq"]), "invalid kernel IRQ label")
        else:
            check(label.keys() == {"status"} and label.get("status") in WITHHELD + ("not_reported",),
                  "invalid withheld kernel IRQ label")
        if vectors.get("status") == "observed":
            check(vectors.keys() == {"status", "vectors"} and type(vectors["vectors"]) is list
                  and len(vectors["vectors"]) <= 1024, "invalid MSI vector list")
            prior = 0
            for row in vectors["vectors"]:
                check(type(row) is dict and row.keys() == {"irq", "mode"}
                      and valid_irq(row["irq"]) and row["irq"] > prior
                      and row["mode"] in ("msi", "msix"), "invalid or unsorted MSI vector")
                prior = row["irq"]
        else:
            check(vectors.keys() == {"status"} and vectors.get("status") in WITHHELD + ("changed", "limit_exceeded"),
                  "invalid withheld MSI vector list")
    else:
        check(result.keys() == {"status"} and status in WITHHELD + ("changed",), "invalid PCI IRQ refusal")
    return {"schema_version": 1, "kind": "offline_pcie_irq_check", "device": device,
            "report_sha256": digest, "result": result, "hardware_authenticity": "not_verified",
            "routing_health": "not_assessed"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.device, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"PCI IRQ evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
