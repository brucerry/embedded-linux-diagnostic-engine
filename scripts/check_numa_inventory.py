#!/usr/bin/env python3
"""Verify a standalone saved NUMA inventory without contacting the target."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded, verify_numa_inventory

CAP = 256 * 1024


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= CAP, "expected bounded NUMA evidence")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and digest == expected_sha256, "report differs from selected SHA-256")
    report = parse(raw)
    verify_numa_inventory(report)
    return {"schema_version": 1, "kind": "offline_numa_inventory_check",
            "report_sha256": digest, "nodes": report["nodes"],
            "same_instant": "not_established", "hardware_identity": "not_verified",
            "performance": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        out = verify(read_bounded(args.report, max_bytes=CAP), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"NUMA inventory rejected: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
