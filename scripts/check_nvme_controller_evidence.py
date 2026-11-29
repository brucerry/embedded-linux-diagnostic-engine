#!/usr/bin/env python3
"""Verify a standalone saved passive NVMe controller report without contacting the target."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import NVME_CONTROLLER, check, parse, read_bounded, verify_nvme_controller

CAP = 8192


def verify(raw, controller, expected_sha256):
    check(type(controller) is str and NVME_CONTROLLER.fullmatch(controller),
          "expected a canonical NVMe controller name")
    check(type(raw) is bytes and 0 < len(raw) <= CAP, "expected bounded NVMe controller evidence")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and digest == expected_sha256, "report differs from selected SHA-256")
    report = parse(raw)
    verify_nvme_controller(report, controller)
    return {"schema_version": 1, "kind": "offline_nvme_controller_check",
            "report_sha256": digest, "observation": report, "physical_identity": "not_verified",
            "drive_health": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--controller", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        out = verify(read_bounded(args.report, max_bytes=CAP), args.controller, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"passive NVMe controller report rejected: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
