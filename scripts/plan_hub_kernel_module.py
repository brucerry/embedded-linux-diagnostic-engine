#!/usr/bin/env python3
"""Bind an independently selected saved module report to saved capabilities."""
import argparse
import json
import sys

from check_hub_evidence import check, equal, read_bounded
from check_kernel_module_evidence import verify as verify_report
from plan_hub_block_scheduler import independent

CONTRACT = {"schema": 1, "scope": "explicit_module_only"}


def verify(cap_raw, cap_sha, report_raw, report_sha, module):
    caps = independent(cap_raw, cap_sha, 131072)
    check(equal(caps.get("capabilities_schema_version"), 1)
          and equal(caps.get("os_target"), "linux")
          and type(caps.get("contracts")) is dict
          and equal(caps["contracts"].get("passive_kernel_module_labels"), CONTRACT),
          "saved capabilities do not declare explicit Linux module labels")
    report = verify_report(report_raw, module, report_sha)
    return {"kind": "saved_kernel_module_card", "module": module,
            "canExecute": False, "hostSampled": False, "changesSettings": False,
            "capabilitiesSHA256": cap_sha, "reportSHA256": report_sha,
            "moduleBinaryIdentity": "not_verified", "deviceFirmware": "not_assessed",
            "evidence": {"status": report["status"], "labels": report["fields"]}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("capabilities", "capabilities-sha256", "report", "report-sha256", "module"):
        parser.add_argument("--" + key, required=True)
    a = parser.parse_args(argv)
    try:
        result = verify(read_bounded(a.capabilities, max_bytes=131072), a.capabilities_sha256,
                        read_bounded(a.report, max_bytes=4096), a.report_sha256, a.module)
    except (ValueError, OSError, RecursionError):
        print("Kernel module card refused: invalid saved bytes, digest, selector or contract.",
              file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
