#!/usr/bin/env python3
"""Verify saved kernel topology labels for one independently selected logical CPU."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 128 * 1024
LABELS = ("package_id", "die_id", "core_id")
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, expected_cpu, expected_sha256):
    check(type(expected_cpu) is int and 0 <= expected_cpu <= 9999999, "invalid selected CPU")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded CPU topology report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == {"schema_version", "kind", "scope", "cpu", "sample_relation",
                         "physical_topology", "state_change", "result"}, "invalid CPU topology fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and type(row["cpu"]) is int and row["cpu"] == expected_cpu
          and row["kind"] == "linux_cpu_topology" and row["scope"] == "kernel_labels_only"
          and row["sample_relation"] == "separate_reads"
          and row["physical_topology"] == "not_verified" and row["state_change"] == "none",
          "unsupported or differently selected CPU topology report")
    result = row["result"]
    check(type(result) is dict, "invalid topology result")
    if result.get("status") == "observed":
        check(result.keys() == set(LABELS) | {"status", "thread_siblings"}, "invalid observed fields")
        for key in LABELS:
            label = result[key]
            check(type(label) is dict, "invalid topology label")
            if label.get("status") == "observed":
                value = label.get("value")
                check(label.keys() == {"status", "value"} and type(value) is int and 0 <= value <= 0x7fffffff,
                      "invalid topology label value")
            else:
                check(label.keys() == {"status"} and label["status"] in WITHHELD + ("kernel_reports_unavailable",),
                      "invalid withheld topology label")
        siblings = result["thread_siblings"]
        check(type(siblings) is dict, "invalid sibling list")
        if siblings.get("status") == "observed":
            cpus = siblings.get("cpus")
            check(siblings.keys() == {"status", "cpus"} and type(cpus) is list and len(cpus) <= 8192
                  and all(type(x) is int and 0 <= x <= 0xffffffff for x in cpus)
                  and all(a < b for a, b in zip(cpus, cpus[1:])), "invalid ordered sibling list")
        else:
            check(siblings.keys() == {"status"} and siblings["status"] in WITHHELD,
                  "invalid withheld sibling list")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid withheld topology result")
    return {"schema_version": 1, "kind": "offline_cpu_topology_check", "cpu": expected_cpu,
            "report_sha256": digest, "scope": row["scope"], "sample_relation": row["sample_relation"],
            "physical_topology": "not_verified", "state_change": "none", "host_sampled": False,
            "result": result}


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
        cli.exit(1, f"CPU topology report rejected: {exc}\n")


if __name__ == "__main__":
    main()
