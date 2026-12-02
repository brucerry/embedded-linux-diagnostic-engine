#!/usr/bin/env python3
"""Verify a saved Engine CPU mask report, without sampling the current host."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

MASKS = ("online", "offline", "present", "possible")
MAX_REPORT = 512 * 1024
MAX_CPUS = 8192
SCOPE = "kernel_cpu_masks_only"


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded CPU mask report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(report.keys() == set(MASKS) | {"schema_version", "kind", "scope", "sample_relation",
                                         "process_affinity", "state_change"}, "invalid CPU mask fields")
    check(type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_cpu_availability" and report["scope"] == SCOPE
          and report["sample_relation"] == "separate_reads"
          and report["process_affinity"] == "not_assessed" and report["state_change"] == "none",
          "unsupported CPU availability contract")
    masks = {}
    for name in MASKS:
        row = report[name]
        check(type(row) is dict, "invalid CPU mask")
        status = row.get("status")
        if status == "observed":
            cpus = row.get("cpus")
            check(row.keys() == {"status", "cpus"} and type(cpus) is list and len(cpus) <= MAX_CPUS
                  and all(type(n) is int and 0 <= n <= 0xffffffff for n in cpus)
                  and all(a < b for a, b in zip(cpus, cpus[1:])), "invalid ordered CPU IDs")
            masks[name] = {"status": status, "count": len(cpus), "cpus": cpus}
        else:
            check(row.keys() == {"status"} and status in ("unavailable", "inaccessible", "invalid"),
                  "invalid withheld CPU mask")
            masks[name] = {"status": status, "count": None, "cpus": None}
    return {"schema_version": 1, "kind": "offline_cpu_availability_check", "report_sha256": digest,
            "scope": SCOPE, "sample_relation": "separate_reads", "masks": masks,
            "process_affinity": "not_assessed", "state_change": "none", "host_sampled": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", required=True)
    p.add_argument("--expected-sha256", required=True)
    a = p.parse_args()
    try:
        print(json.dumps(verify(read_bounded(a.report, max_bytes=MAX_REPORT), a.expected_sha256),
                         sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(1, f"CPU mask report rejected: {exc}\n")


if __name__ == "__main__":
    main()
