#!/usr/bin/env python3
"""Check a saved PCI device correlation for an independently selected Linux interface."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_network_driver_binding import label

WITHHELD = ("unavailable", "inaccessible", "invalid", "changed", "no_backing_device", "not_pci")


def verify(raw, interface, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid PCI device report size")
    check(label(interface, 15), "invalid interface selector")
    check(type(expected_sha256) is str and re.fullmatch("[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
          and doc.get("kind") == "network_pci_device" and doc.get("interface") == interface,
          "unsupported report or different interface")
    state = doc.get("status")
    check(state in ("observed", *WITHHELD), "invalid observation status")
    base = {"schema_version", "kind", "interface", "status"}
    result = {"schema_version": 1, "kind": "offline_network_pci_device_check", "interface": interface,
              "status": state, "report_sha256": digest, "device_sampled": False,
              "link_health": "not_assessed"}
    if state != "observed":
        check(doc.keys() == base, "withheld report cannot contain a PCI address")
        return result
    check(doc.keys() == base | {"pci_bdf"}, "unexpected observation fields")
    bdf = doc["pci_bdf"]
    check(type(bdf) is str and re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]", bdf),
          "expected canonical PCI address")
    result["pci_bdf"] = bdf
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.report), args.interface, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"PCI device report rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
