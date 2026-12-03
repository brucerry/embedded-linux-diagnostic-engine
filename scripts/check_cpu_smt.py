#!/usr/bin/env python3
"""Verify a saved Linux SMT activity and policy snapshot without reading the host."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, equal, parse, read_bounded

LIMIT = 4096
WITHHELD = ("unavailable", "inaccessible", "invalid")
CONTROL = ("on", "off", "forceoff", "notsupported", "notimplemented")


def valid_policy(value):
    return type(value) is str and (value in CONTROL or
        (re.fullmatch(r"[1-9][0-9]{0,9}", value) and int(value) <= 2147483647))


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded SMT report")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    expected = {"schema_version": 1, "kind": "linux_cpu_smt", "scope": "kernel_smt_status",
                "sample_relation": "separate_reads", "state_change": "none",
                "topology_verified": False}
    check(row.keys() == expected.keys() | {"result"} and
          all(equal(row[k], v) for k, v in expected.items()), "invalid SMT scope")
    result = row["result"]
    check(type(result) is dict and "status" in result, "invalid SMT result")
    if result["status"] == "observed":
        check(result.keys() == {"status", "active", "control_policy"}, "invalid SMT fields")
        for key in ("active", "control_policy"):
            field = result[key]
            check(type(field) is dict and "status" in field, "invalid SMT field")
            if field["status"] == "observed":
                value = field.get("value")
                check(field.keys() == {"status", "value"} and
                      (type(value) is bool if key == "active" else valid_policy(value)),
                      "invalid observed SMT value")
            else:
                check(field.keys() == {"status"} and field["status"] in WITHHELD,
                      "invalid withheld SMT field")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid unavailable SMT result")
    return {**expected, "kind": "offline_cpu_smt_check", "report_sha256": digest,
            "result": result, "host_sampled": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", required=True)
    p.add_argument("--expected-sha256", required=True)
    a = p.parse_args()
    try:
        print(json.dumps(verify(read_bounded(a.report, max_bytes=LIMIT), a.expected_sha256),
                         sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(1, f"CPU SMT report rejected: {exc}\n")


if __name__ == "__main__":
    main()
