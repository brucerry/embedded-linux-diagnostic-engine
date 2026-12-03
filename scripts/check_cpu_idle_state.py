#!/usr/bin/env python3
"""Verify a saved kernel idle-state descriptor without sampling a host."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
WITHHELD = ("unavailable", "inaccessible", "invalid")
FIELDS = ("name", "exit_latency_us", "target_residency_us", "disabled")


def verify(raw, cpu, state, expected_sha256):
    check(type(cpu) is int and 0 <= cpu <= 9999999, "invalid selected CPU")
    check(type(state) is int and 0 <= state <= 4095, "invalid selected idle state")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded idle-state report")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "cpu", "state_index", "scope",
                            "sample_relation", "runtime_residency_measured", "state_change",
                            "result"}, "invalid idle-state report fields")
    check(type(report["schema_version"]) is int and report["schema_version"] == 1
          and type(report["cpu"]) is int and report["cpu"] == cpu
          and type(report["state_index"]) is int and report["state_index"] == state
          and report["kind"] == "linux_cpu_idle_state"
          and report["scope"] == "kernel_idle_state_descriptor"
          and report["sample_relation"] == "separate_reads"
          and report["runtime_residency_measured"] is False
          and report["state_change"] == "none", "invalid evidence scope or different selector")
    result = report["result"]
    check(type(result) is dict and "status" in result, "invalid idle-state result")
    if result["status"] == "observed":
        check(result.keys() == set(FIELDS) | {"status"}, "invalid observed result")
        for key in FIELDS:
            field = result[key]
            check(type(field) is dict and "status" in field, "invalid descriptor field")
            if field["status"] != "observed":
                check(field.keys() == {"status"} and field["status"] in WITHHELD,
                      "invalid withheld descriptor field")
                continue
            check(field.keys() == {"status", "value"}, "invalid observed descriptor field")
            value = field["value"]
            if key == "disabled":
                check(type(value) is bool, "disable flag is not boolean")
            elif key == "name":
                check(type(value) is str and bool(value) and len(value.encode("utf-8")) <= 128
                      and all(not (ord(c) < 32 or 127 <= ord(c) <= 159) for c in value),
                      "invalid idle-state label")
            else:
                check(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
                      and int(value) <= 0xffffffffffffffff, "invalid unsigned microseconds")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid withheld idle-state result")
    return {"schema_version": 1, "kind": "offline_cpu_idle_state_check",
            "cpu": cpu, "state_index": state, "report_sha256": digest,
            "scope": report["scope"], "result": result, "host_sampled": False,
            "runtime_residency_measured": False, "state_change": "none"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--cpu", required=True, type=int)
    cli.add_argument("--state", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        value = verify(read_bounded(args.report, max_bytes=LIMIT), args.cpu,
                       args.state, args.expected_sha256)
        print(json.dumps(value, sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"CPU idle-state report rejected: {exc}\n")


if __name__ == "__main__":
    main()
