#!/usr/bin/env python3
"""Verify saved kernel scheduler capacity evidence for one independently selected CPU."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096


def verify(raw, expected_cpu, expected_sha256):
    check(type(expected_cpu) is int and 0 <= expected_cpu <= 9999999, "invalid selected CPU")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded CPU capacity report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == {"schema_version", "kind", "scope", "cpu", "performance_measured",
                         "state_change", "result"}, "invalid CPU capacity fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and type(row["cpu"]) is int and row["cpu"] == expected_cpu
          and row["kind"] == "linux_cpu_capacity" and row["scope"] == "kernel_scheduler_scale"
          and row["performance_measured"] is False and row["state_change"] == "none",
          "unsupported or differently selected CPU capacity report")
    result = row["result"]
    check(type(result) is dict, "invalid capacity result")
    status = result.get("status")
    if status == "observed":
        value = result.get("value")
        check(result.keys() == {"status", "value"} and type(value) is str
              and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
              and int(value) <= 0xffffffffffffffff, "invalid observed capacity")
    else:
        check(result.keys() == {"status"} and status in ("unavailable", "inaccessible", "invalid", "changed"),
              "invalid withheld capacity result")
    return {"schema_version": 1, "kind": "offline_cpu_capacity_check", "cpu": expected_cpu,
            "report_sha256": digest, "scope": row["scope"], "performance_measured": False,
            "state_change": "none", "host_sampled": False, "result": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--cpu", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report, max_bytes=LIMIT), args.cpu,
                                args.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"CPU capacity report rejected: {exc}\n")


if __name__ == "__main__":
    main()
