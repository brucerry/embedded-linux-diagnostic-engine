#!/usr/bin/env python3
"""Cross-reference one selected PCI address in two saved accelerator reports."""
import argparse
import hashlib
import json
import re

from check_accelerator_interfaces import WITHHELD, verify as validate_interfaces
from check_hub_evidence import MAX_BYTES, PCI_BDF, check, parse, read_bounded
from check_nvidia_capture_evidence import verify as validate_nvidia

CLASS_CODES = {"03": "display_controller", "12": "processing_accelerator_class"}
PCI_LIMIT = 4096


def correlate(inventory, inventory_sha, interfaces, interfaces_sha, bdf, nvidia=None, nvidia_sha=None):
    check(type(bdf) is str and PCI_BDF.fullmatch(bdf), "expected a canonical PCI address")
    check(type(inventory) is bytes and 0 < len(inventory) <= MAX_BYTES,
          "invalid inventory report size")
    check(type(inventory_sha) is str and re.fullmatch("[0-9a-f]{64}", inventory_sha)
          and hashlib.sha256(inventory).hexdigest() == inventory_sha, "inventory SHA-256 differs")
    coverage = validate_interfaces(interfaces, interfaces_sha)
    inv = parse(inventory)
    check(type(inv) is dict and inv.keys() == {"schema_version", "kind", "status", "scan_capped", "unresolved_entries",
                         "runtime_probe", "candidates"} and type(inv["schema_version"]) is int
          and inv["schema_version"] == 1 and inv["kind"] == "pci_accelerator_inventory"
          and inv["runtime_probe"] == "not_performed", "unsupported inventory")
    status, capped, unresolved, rows = (inv[k] for k in (
        "status", "scan_capped", "unresolved_entries", "candidates"))
    check(type(capped) is bool and type(rows) is list, "invalid inventory fields")
    if status in WITHHELD:
        check(not capped and unresolved is None and not rows, "withheld inventory supplied rows")
    else:
        check(status in ("observed", "partial") and type(unresolved) is int and 0 <= unresolved
              and unresolved + len(rows) <= PCI_LIMIT and (status == "partial") == (capped or unresolved > 0),
              "invalid inventory coverage")
    selected_class = selected_vendor = None
    previous = ""
    for row in rows:
        check(type(row) is dict and row.keys() == {"bdf", "class", "kind", "vendor", "device", "driver_binding"},
              "unexpected inventory candidate fields")
        address, pci_class = row["bdf"], row["class"]
        check(type(address) is str and PCI_BDF.fullmatch(address) and address > previous,
              "invalid duplicate or out-of-order PCI address")
        check(type(pci_class) is str and re.fullmatch("[0-9a-f]{6}", pci_class)
              and row["kind"] == CLASS_CODES.get(pci_class[:2]) and pci_class[:2] in CLASS_CODES,
              "inconsistent accelerator class")
        if address == bdf:
            selected_class = row["kind"]
            selected_vendor = row["vendor"]
        previous = address
    raw = parse(interfaces)
    matched = {key: [entry["name"] for entry in raw[key]["registrations"] if entry["pci_function"] == bdf]
               for key in ("drm_render", "compute_accel")}
    count = sum(map(len, matched.values()))
    if selected_class and count:
        relation = "address_listed_in_both"
    elif (status == "observed"
          and all(coverage[k]["status"] == "observed" for k in matched)
          and all(entry["parent_status"] == "observed"
                  for k in matched for entry in raw[k]["registrations"])):
        relation = "not_listed_in_both"
    else:
        relation = "insufficient_scan_coverage"
    result = {"schema_version": 1, "kind": "offline_accelerator_pci_correlation",
            "pci_bdf": bdf, "inventory_report_sha256": inventory_sha,
            "interfaces_report_sha256": interfaces_sha, "inventory_scan_status": status,
            "registration_scan_status": {k: coverage[k]["status"] for k in matched},
            "inventory_class": selected_class, "registrations": matched, "relationship": relation,
            "same_instant": "not_established", "health": "not_assessed"}
    check((nvidia is None) == (nvidia_sha is None), "supply the NVML report and its digest together")
    if nvidia is not None:
        check(type(selected_vendor) is dict and selected_vendor == {"status": "observed", "value": "10de"},
              "selected inventory entry does not establish NVIDIA vendor ID")
        checked = validate_nvidia(nvidia, bdf, nvidia_sha)
        result["nvidia_capture"] = {
            "relationship": "same_bdf_and_inventory_vendor",
            "report_sha256": checked["report_sha256"], "metrics": checked["metrics"],
            "hardware_authenticity": "not_verified", "same_driver_load": "not_established",
        }
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("inventory", "inventory-sha256", "interfaces", "interfaces-sha256", "device"):
        cli.add_argument("--" + arg, required=True)
    cli.add_argument("--nvidia-report", help="saved offline NVML decode; never queries a driver")
    cli.add_argument("--nvidia-sha256", help="independently recorded NVML decode digest")
    args = cli.parse_args()
    if (args.nvidia_report is None) != (args.nvidia_sha256 is None):
        cli.error("supply --nvidia-report and --nvidia-sha256 together")
    try:
        print(json.dumps(correlate(read_bounded(args.inventory), args.inventory_sha256,
                                   read_bounded(args.interfaces), args.interfaces_sha256,
                                   args.device,
                                   read_bounded(args.nvidia_report) if args.nvidia_report else None,
                                   args.nvidia_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Accelerator correlation rejected: {exc}\n")


if __name__ == "__main__":
    main()
