#!/usr/bin/env python3
"""Validate one saved Linux VM counter snapshot without reading /proc."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

UNITS = {
    "pswpin": "pages", "pswpout": "pages", "pgscan_kswapd": "pages", "pgscan_direct": "pages",
    "pgmajfault": "events", "oom_kill": "events",
}
LIMIT = 4096


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid vmstat report size")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and digest == expected_sha256, "report differs from selected SHA-256")
    report = parse(raw)
    scope = "system_wide_vm_event_counters"
    check(report.keys() == {"schema_version", "kind", "scope", "sampled_rate", "counters"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_vmstat_reclaim" and report["scope"] == scope
          and report["sampled_rate"] is False, "invalid vmstat report scope")
    counters = report["counters"]
    check(type(counters) is dict and counters.keys() == UNITS.keys(), "unexpected counters")
    for key, unit in UNITS.items():
        row = counters[key]
        check(type(row) is dict and row.keys() == {"unit", "observation"}
              and row["unit"] == unit, "unexpected counter unit")
        measurement = row["observation"]
        check(type(measurement) is dict, "invalid counter observation")
        status = measurement.get("status")
        if status == "observed":
            value = measurement.get("value")
            check(measurement.keys() == {"status", "value"} and type(value) is str
                  and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
                  and int(value) <= (1 << 64) - 1, "invalid VM count")
        else:
            check(measurement.keys() == {"status"}
                  and status in ("unavailable", "inaccessible", "invalid"), "invalid withheld VM count")
    return {"schema_version": 1, "kind": "offline_vmstat_report_check", "report_sha256": digest,
            "scope": scope, "counters": counters, "boot_continuity": "not_verified",
            "rate": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"VM counter snapshot rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
