#!/usr/bin/env python3
"""Verify a saved Linux block transfer report without probing the host."""
import argparse
import re
import sys
import json
from check_hub_evidence import check, equal, read_bounded
from plan_hub_block_scheduler import independent

DISK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", re.ASCII)
DECIMAL = re.compile(r"0|[1-9][0-9]{0,19}", re.ASCII)
SCOPE = "kernel_queue_transfer_limits_only"
CONTRACT = {"schema": 1, "scope": SCOPE, "value_encoding": "decimal_string",
            "state_change": "none"}
REPORT = {"schema_version": 1, "kind": "linux_block_transfer_limits", "scope": SCOPE,
          "sample_relation": "separate_reads", "device_opened": False,
          "throughput_measured": False, "state_change": "none"}
FIELDS = {
    "configured_request_limit": ("bytes", 1024),
    "hardware_transfer_limit": ("bytes", 1024),
    "max_segment_size": ("bytes", 1),
    "max_segments": ("count", 1),
}
UNOBSERVED = ("unavailable", "inaccessible", "invalid")


def verify(caps, cap_sha, disk, raw, sha):
    check(type(disk) is str and DISK.fullmatch(disk) is not None,
          "expected one selected whole disk")
    cap = independent(caps, cap_sha, 131072)
    check(equal(cap.get("capabilities_schema_version"), 1)
          and equal(cap.get("os_target"), "linux") and type(cap.get("contracts")) is dict
          and equal(cap["contracts"].get("passive_block_transfer_limits"), CONTRACT),
          "saved capabilities do not declare this exact read-only contract")
    data = independent(raw, sha, 4096)
    check(data.keys() == REPORT.keys() | {"device", "result"}
          and all(equal(data.get(k), v) for k, v in REPORT.items())
          and equal(data.get("device"), disk), "report scope or selected disk differs")
    result = data["result"]
    check(type(result) is dict and "status" in result, "missing transfer-limit status")
    if result["status"] != "observed":
        check(result.keys() == {"status"} and result["status"] in (*UNOBSERVED, "changed"),
              "unobserved report must not contain limits")
    else:
        check(result.keys() == FIELDS.keys() | {"status"}, "wrong transfer-limit fields")
        for key, (unit, multiple) in FIELDS.items():
            row = result[key]
            check(type(row) is dict and "status" in row, "missing label status")
            if row["status"] == "observed":
                value = row.get("value")
                check(row.keys() == {"status", "unit", "value"} and row["unit"] == unit
                      and type(value) is str and DECIMAL.fullmatch(value) is not None
                      and int(value) <= 2**64 - 1 and int(value) % multiple == 0,
                      "invalid label unit, range or decimal encoding")
            else:
                check(row.keys() == {"status"} and row["status"] in UNOBSERVED,
                      "unobserved label must not contain a unit or value")
    return {"device": disk, "canExecute": False, "hostSampled": False,
            "changesSettings": False, "capabilitiesSHA256": cap_sha,
            "reportSHA256": sha, "evidence": result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("device", "capabilities", "capabilities-sha256", "report", "report-sha256"):
        parser.add_argument("--" + arg, required=True)
    args = parser.parse_args(argv)
    try:
        outcome = verify(read_bounded(args.capabilities, max_bytes=131072),
                         args.capabilities_sha256, args.device,
                         read_bounded(args.report, max_bytes=4096), args.report_sha256)
    except (OSError, ValueError, RecursionError):
        print("Transfer-limit handoff refused: invalid saved bytes, digest, disk or schema.",
              file=sys.stderr)
        return 1
    print(json.dumps(outcome, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
