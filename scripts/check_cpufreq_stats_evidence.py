#!/usr/bin/env python3
"""Validate saved, explicitly selected CPUFreq statistics without sampling hardware."""
import argparse
import hashlib
import json
import re

from check_cpufreq_policy_evidence import valid_policy
from check_hub_evidence import check, parse, read_bounded

MAX_BYTES = 16384
MAX_ROWS = 128
WITHHELD = ("unavailable", "inaccessible", "invalid")
BASE = {"schema_version", "kind", "policy", "status"}


def uint(value):
    check(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", value),
          "expected unsigned decimal string")
    result = int(value)
    check(result <= (1 << 64) - 1, "counter exceeds u64")
    return result


def reading(field, content_key):
    check(type(field) is dict and type(field.get("status")) is str, "invalid statistic")
    if field["status"] == "observed":
        check(field.keys() == {"status", content_key}, "unexpected statistic fields")
        return True
    check(field.keys() == {"status"} and field["status"] in WITHHELD, "invalid withheld statistic")
    return False


def verify(raw, policy, expected_sha256=None):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "invalid CPUFreq statistics report size")
    check(valid_policy(policy), "invalid policy selector")
    sha = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None:
        check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
              "invalid digest")
        check(sha == expected_sha256, "report differs from selected SHA-256")
    report = parse(raw)
    check(type(report.get("schema_version")) is int and report["schema_version"] == 1
          and report.get("kind") == "cpufreq_stats" and report.get("policy") == policy,
          "unsupported report or different policy")
    status = report.get("status")
    check(type(status) is str and status in ("observed", "changed", *WITHHELD), "invalid policy state")
    fields = {}
    if status == "observed":
        check(report.keys() == BASE | {"sample_relation", "continuity", "total_transitions", "time_in_state"}
              and report["sample_relation"] == "separate_reads" and report["continuity"] == "not_assessed",
              "unexpected CPUFreq statistics scope")
        total, residence = report["total_transitions"], report["time_in_state"]
        if reading(total, "value"):
            uint(total["value"])
        if reading(residence, "rows"):
            rows = residence["rows"]
            check(type(rows) is list and 0 < len(rows) <= MAX_ROWS, "invalid residency row count")
            prior = 0
            for row in rows:
                check(type(row) is dict and row.keys() == {"frequency_khz", "user_time_ticks"},
                      "invalid residency row")
                freq = uint(row["frequency_khz"])
                check(freq > prior, "expected sorted, unique, positive frequencies")
                prior = freq
                uint(row["user_time_ticks"])
        fields = {"total_transitions": total, "time_in_state": residence}
    else:
        check(report.keys() == BASE, "unobserved policy cannot contain statistics")
    return {"schema_version": 1, "kind": "offline_cpufreq_stats_check", "policy": policy,
            "status": status, "fields": fields, "report_sha256": sha,
            "digest_selection": "matched" if expected_sha256 else "unbound",
            "continuity": "not_assessed", "throttling": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--policy", required=True)
    cli.add_argument("--expected-sha256")
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=MAX_BYTES), args.policy, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"CPUFreq statistics report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
