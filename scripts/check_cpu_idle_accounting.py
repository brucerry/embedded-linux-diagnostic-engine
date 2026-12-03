#!/usr/bin/env python3
"""Verify a saved CPUIdle accounting snapshot without reading the host."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, equal, parse, read_bounded

LIMIT = 4096
U64_MAX = (1 << 64) - 1
COUNTERS = {"usage", "kernel_accounted_time_us", "rejected"}
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, expected_sha256, cpu, state):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded accounting report")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    check(type(cpu) is int and 0 <= cpu <= 9_999_999, "CPU selection out of range")
    check(type(state) is int and 0 <= state <= 4095, "state selection out of range")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    expected = {"schema_version": 1, "kind": "linux_cpu_idle_accounting",
                "cpu": cpu, "state_index": state, "scope": "kernel_cpuidle_accounting",
                "sample_relation": "separate_reads", "hardware_residency_measured": False,
                "state_change": "none"}
    check(report.keys() == expected.keys() | {"result"} and
          all(equal(report[k], v) for k, v in expected.items()),
          "invalid accounting scope or selected CPU/state")
    result = report["result"]
    check(type(result) is dict and "status" in result, "invalid accounting result")
    if result["status"] == "observed":
        check(result.keys() == COUNTERS | {"status"}, "invalid observed counter set")
        for key in COUNTERS:
            field = result[key]
            check(type(field) is dict and "status" in field, "invalid counter field")
            if field["status"] == "observed":
                value = field.get("value")
                check(field.keys() == {"status", "value"} and type(value) is str and
                      re.fullmatch(r"(?:0|[1-9][0-9]{0,19})", value) and
                      int(value) <= U64_MAX, "invalid canonical unsigned counter")
            else:
                check(field.keys() == {"status"} and field["status"] in WITHHELD,
                      "invalid withheld counter")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid unavailable result")
    return {**expected, "kind": "offline_cpu_idle_accounting_check", "report_sha256": digest,
            "result": result, "host_sampled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--state", type=int, required=True)
    args = parser.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256,
                        args.cpu, args.state)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"CPU idle accounting report rejected: {exc}\n")


if __name__ == "__main__":
    main()
