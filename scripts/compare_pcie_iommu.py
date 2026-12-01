#!/usr/bin/env python3
"""Compare two saved, independently pinned IOMMU reports for one PCI BDF."""
import argparse
import json

from check_hub_evidence import read_bounded
from check_pcie_iommu import LIMIT, verify


def compare(before, before_sha256, after, after_sha256, device):
    a = verify(before, device, before_sha256)["result"]
    b = verify(after, device, after_sha256)["result"]
    out = {
        "schema_version": 1, "kind": "offline_pcie_iommu_comparison",
        "device": device, "before_sha256": before_sha256, "after_sha256": after_sha256,
        "before_status": a["status"], "after_status": b["status"],
        "hardware_identity": "not_verified", "boot_continuity": "not_verified",
        "dma_isolation": "not_assessed",
    }
    if a["status"] != "observed" or b["status"] != "observed":
        return dict(out, status="not_comparable")
    old, new = set(a["pci_members"]), set(b["pci_members"])
    return dict(out, status="compared", added_pci_members=sorted(new - old),
                removed_pci_members=sorted(old - new),
                before_group=a["group"], after_group=b["group"],
                before_other_members=a["other_members"],
                after_other_members=b["other_members"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--device", required=True)
    for label in ("before", "after"):
        cli.add_argument("--"+label, required=True)
        cli.add_argument("--"+label+"-sha256", required=True,
                         help="independently recorded SHA-256")
    args = cli.parse_args()
    try:
        result = compare(read_bounded(args.before, max_bytes=LIMIT), args.before_sha256,
                         read_bounded(args.after, max_bytes=LIMIT), args.after_sha256,
                         args.device)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"IOMMU comparison rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
