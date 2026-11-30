#!/usr/bin/env python3
"""Check a caller-selected saved block-window report; no device access."""
import argparse
import hashlib
import json
import re

from check_block_stats_evidence import FIELDS, valid_device
from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
MAX_U64 = 2**64 - 1
BASE = {"schema_version", "kind", "device", "requested_wait_ms", "throughput_measured", "status"}
REASONS = {"boot_identity_unavailable", "diskseq_unavailable", "identity_changed",
           "unavailable", "inaccessible", "invalid", "invalid_counter_layout"}


def decimal(text):
    return type(text) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", text) and int(text) <= MAX_U64


def verify(raw, device, requested_wait_ms, expected_sha):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid block-window report size")
    check(valid_device(device) and type(requested_wait_ms) is int and 1 <= requested_wait_ms <= 2000,
          "invalid selected device or wait")
    check(type(expected_sha) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha) and
          hashlib.sha256(raw).hexdigest() == expected_sha, "report differs from selected SHA-256")
    report = parse(raw)
    check(type(report) is dict and type(report.get("schema_version")) is int
          and report["schema_version"] == 1 and report.get("kind") == "block_io_window"
          and report.get("device") == device and type(report.get("requested_wait_ms")) is int
          and report["requested_wait_ms"] == requested_wait_ms
          and report.get("throughput_measured") is False, "wrong block-window scope, device, or wait")
    if report.get("status") == "not_comparable":
        reason = report.get("reason")
        check(report.keys() == BASE | {"reason"} and type(reason) is str and reason in REASONS,
              "invalid refusal or unexpected measurements")
        return {"schema_version": 1, "kind": "offline_block_window_check",
                "report_sha256": expected_sha, "device": device, "status": "not_comparable",
                "reason": reason, "device_identity_independently_verified": False,
                "throughput_measured": False}
    check(report.keys() == BASE | {"continuity", "sample_start_interval_ms", "counters"}
          and report["status"] == "observed" and report["continuity"] == "same_boot_diskseq_and_sysfs_inode"
          and type(report["sample_start_interval_ms"]) is int
          and requested_wait_ms <= report["sample_start_interval_ms"] <= MAX_U64,
          "invalid observed block-window report")
    counters = report["counters"]
    check(type(counters) is dict and set(counters) in (set(FIELDS[:n]) for n in (11, 15, 17)),
          "unexpected counter layout")
    for key, val in counters.items():
        check(type(val) is dict, "invalid counter")
        status = val.get("status")
        if key == "in_flight":
            check(status == "gauge" and val.keys() == {"status", "before", "after"}
                  and decimal(val["before"]) and decimal(val["after"]), "invalid in-flight gauge")
        elif status == "observed":
            check(val.keys() == {"status", "delta"} and decimal(val["delta"]), "invalid counter delta")
        elif status == "decreased_or_reset":
            check(val.keys() == {"status"}, "reset must not have a delta")
        else:
            check(key in FIELDS[11:] and status == "not_comparable"
                  and val.keys() == {"status", "reason"} and val["reason"] == "field_missing",
                  "invalid unavailable counter")
    return {"schema_version": 1, "kind": "offline_block_window_check",
            "report_sha256": expected_sha, "device": device, "status": "observed",
            "reported_counter_fields": len(counters), "device_identity_independently_verified": False,
            "throughput_measured": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--sample-ms", type=int, required=True)
    cli.add_argument("--expected-sha256", required=True)
    a = cli.parse_args()
    try:
        result = verify(read_bounded(a.report, max_bytes=LIMIT), a.device, a.sample_ms, a.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Block-window report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
