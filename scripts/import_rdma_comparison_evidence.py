#!/usr/bin/env python3
"""Create a versioned Hub preview receipt from two independently selected RDMA inputs."""
import argparse
import json

from check_hub_evidence import read_bounded
from check_passive_rdma_report import CAPTURE_LIMIT, compare


def make_receipt(report_raw, capture_raw, device, port, report_sha256, capture_sha256):
    evidence = compare(report_raw, capture_raw, device, port, report_sha256, capture_sha256)
    return {
        "schema_version": 1,
        "kind": "rdma_saved_comparison_import_receipt",
        "source_authentication": "not_verified",
        "execution": "none",
        "inputs": {"report_sha256": evidence["report_sha256"], "capture_sha256": evidence["capture_sha256"]},
        "selection": evidence["report_selection"],
        "observation": {
            "status": evidence["status"],
            "attribute_comparisons": evidence["attributes"],
            "capture_attribution": evidence["capture_attribution"],
            "physical_device_verified": False,
            "throughput_measured": False,
        },
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("report", "report-sha256", "capture", "capture-sha256", "device"):
        cli.add_argument("--" + field, required=True)
    cli.add_argument("--port", type=int, required=True)
    args = cli.parse_args()
    try:
        receipt = make_receipt(
            read_bounded(args.report, max_bytes=CAPTURE_LIMIT),
            read_bounded(args.capture, max_bytes=CAPTURE_LIMIT),
            args.device, args.port, args.report_sha256, args.capture_sha256,
        )
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"RDMA comparison import rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
