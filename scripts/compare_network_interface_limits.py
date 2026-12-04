#!/usr/bin/env python3
"""Compare two saved MTU and transmit-queue snapshots without sampling the interface."""
import argparse
import json

from check_hub_evidence import read_bounded
from check_network_interface_limits import FIELDS, REPORT_BOUND, verify


def compare(before, after, interface, expected_before, expected_after):
    first = verify(before, interface, expected_before)
    second = verify(after, interface, expected_after)
    fields = {}
    for field in FIELDS:
        left, right = first.get(field), second.get(field)
        comparable = left is not None and right is not None and (
            left["status"] == right["status"] == "observed"
        )
        fields[field] = {
            "status": ("unchanged" if left["value"] == right["value"] else "changed")
            if comparable else "not_comparable",
            "before": left, "after": right,
        }
    return {
        "schema_version": 1, "kind": "offline_network_interface_limits_comparison",
        "interface": interface, "before_sha256": first["report_sha256"],
        "after_sha256": second["report_sha256"], "before_status": first["status"],
        "after_status": second["status"], "fields": fields,
        "same_interface_instance": "not_verified", "capture_order": "caller_supplied",
        "throughput": "not_assessed", "path_mtu": "not_assessed", "device_sampled": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", required=True)
    cli.add_argument("--after", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-before-sha256", required=True)
    cli.add_argument("--expected-after-sha256", required=True)
    args = cli.parse_args()
    try:
        result = compare(read_bounded(args.before, max_bytes=REPORT_BOUND),
                         read_bounded(args.after, max_bytes=REPORT_BOUND), args.interface,
                         args.expected_before_sha256, args.expected_after_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Interface limits comparison rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
