#!/usr/bin/env python3
"""Verify the schema and arithmetic of a saved VM counter window, not its origin."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_vmstat_evidence import LIMIT, UNITS

READ_FAILURES = ("unavailable", "inaccessible", "invalid")
WINDOW_FAILURES = READ_FAILURES + (
    "boot_identity_unavailable", "boot_identity_changed_or_unavailable",
    "monotonic_interval_unverified",
)
BASE = {"schema_version", "kind", "scope", "requested_wait_ms", "sampled_rate", "status"}


def count(value):
    check(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
          and int(value) < 1 << 64, "invalid unsigned decimal count")
    return int(value)


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid VM counter window size")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256,
          "report differs from selected SHA-256")
    report = parse(raw)
    check(BASE <= report.keys()
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_vmstat_window"
          and report["scope"] == "system_wide_vm_event_counters"
          and report["sampled_rate"] is False, "invalid VM counter window scope")
    wait = report["requested_wait_ms"]
    check(type(wait) is int and 1 <= wait <= 2000, "invalid requested wait")
    if report["status"] == "not_comparable":
        check(report.keys() == BASE | {"reason"}
              and report["reason"] in WINDOW_FAILURES, "invalid refused window")
    else:
        check(report.keys() == BASE | {"continuity", "sample_start_interval_ms", "counters"}
              and report["status"] == "observed"
              and report["continuity"] == "same_open_proc_file_and_boot",
              "invalid observed window")
        interval = report["sample_start_interval_ms"]
        check(type(interval) is int and wait <= interval < 1 << 128, "invalid elapsed interval")
        counters = report["counters"]
        check(type(counters) is dict and counters.keys() == UNITS.keys(), "unexpected counters")
        for key, unit in UNITS.items():
            row = counters[key]
            check(type(row) is dict and row.keys() == {"unit", "result"}
                  and row["unit"] == unit and type(row["result"]) is dict,
                  "invalid counter row")
            result = row["result"]
            status = result.get("status")
            if status == "not_comparable":
                check(result.keys() == {"status", "before_status", "after_status"},
                      "invalid withheld counter result")
                a, b = result["before_status"], result["after_status"]
                check(a in ("observed", "unavailable", "invalid")
                      and b in ("observed", "unavailable", "invalid")
                      and (a, b) != ("observed", "observed"), "invalid withheld counter states")
            else:
                fields = {"status", "before", "after"}
                check(status in ("decreased_or_reset", "observed")
                      and result.keys() == (fields | {"delta"} if status == "observed" else fields),
                      "invalid reported counter result")
                change = count(result["after"]) - count(result["before"])
                if status == "observed":
                    check(change >= 0 and count(result["delta"]) == change, "counter delta mismatch")
                else:
                    check(change < 0, "invalid decrease or reset")
    return {"schema_version": 1, "kind": "offline_vmstat_window_check",
            "report_sha256": digest, "window": report, "boot_continuity": "not_verified",
            "rate": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"VM counter window rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
