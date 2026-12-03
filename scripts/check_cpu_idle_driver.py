#!/usr/bin/env python3
"""Verify a saved CPUIdle driver/governor label report, without reading sysfs."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded driver report")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    expected = {"schema_version": 1, "kind": "linux_cpu_idle_driver",
                "scope": "kernel_cpuidle_policy_labels", "sample_relation": "separate_reads",
                "runtime_residency_measured": False, "state_change": "none"}
    check(report.keys() == expected.keys() | {"result"} and
          all(type(report[k]) is type(v) and report[k] == v for k, v in expected.items()),
          "invalid driver report scope")
    result = report["result"]
    check(type(result) is dict and "status" in result, "invalid driver result")
    if result["status"] == "observed":
        check(result.keys() == {"status", "driver", "governor", "governor_attribute"}
              and result["governor_attribute"] in ("current_governor_ro", "current_governor"),
              "invalid observed driver result")
        for key in ("driver", "governor"):
            field = result[key]
            check(type(field) is dict and "status" in field, "invalid label field")
            if field["status"] == "observed":
                check(field.keys() == {"status", "value"} and type(field["value"]) is str
                      and field["value"] != "none"
                      and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", field["value"]),
                      "invalid kernel label")
            else:
                check(field.keys() == {"status"} and field["status"] in WITHHELD,
                      "invalid withheld label")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid unavailable result")
    return {**expected, "kind": "offline_cpu_idle_driver_check", "report_sha256": digest,
            "result": result, "host_sampled": False}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--report", required=True)
    args.add_argument("--expected-sha256", required=True)
    cli = args.parse_args()
    try:
        report = verify(read_bounded(cli.report, max_bytes=LIMIT), cli.expected_sha256)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        args.exit(1, f"CPU idle-driver report rejected: {exc}\n")


if __name__ == "__main__":
    main()
