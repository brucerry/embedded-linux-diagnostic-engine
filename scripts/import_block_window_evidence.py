#!/usr/bin/env python3
"""Summarize one planned block-window report for offline controller review."""
import argparse
import json
import re

from check_block_window_evidence import LIMIT, verify
from check_hub_evidence import check, read_bounded, read_selected_json
from plan_hub_block_window import plan


def load_receipt(capabilities_path, capabilities_sha, report_path, report_sha, device, sample_ms):
    check(all(type(digest) is str and re.fullmatch(r"[a-f0-9]{64}", digest)
              for digest in (capabilities_sha, report_sha)),
          "expected both selected lowercase SHA-256 digests")
    selected = plan(read_selected_json(capabilities_path, capabilities_sha), device, sample_ms)
    verified = verify(read_bounded(report_path, max_bytes=LIMIT), device, sample_ms, report_sha)
    item = {
        "status": verified["status"],
        "device_identity_independently_verified": False,
        "throughput_measured": False,
    }
    if verified["status"] == "observed":
        item["reported_counter_fields"] = verified["reported_counter_fields"]
    else:
        item["reason"] = verified["reason"]
    return {
        "schema_version": 1,
        "kind": "block_window_import_receipt",
        "source_authentication": "not_verified",
        "execution": "none",
        "inputs": {"capabilities_sha256": capabilities_sha, "report_sha256": report_sha},
        "selection": {"device": device, "sample_ms": sample_ms, "argv": selected["argv"]},
        "observation": item,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capabilities", required=True)
    cli.add_argument("--capabilities-sha256", required=True)
    cli.add_argument("--report", required=True)
    cli.add_argument("--report-sha256", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--sample-ms", type=int, required=True)
    args = cli.parse_args()
    try:
        result = load_receipt(args.capabilities, args.capabilities_sha256, args.report,
                              args.report_sha256, args.device, args.sample_ms)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Block-window import rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
