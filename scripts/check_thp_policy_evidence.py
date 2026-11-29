#!/usr/bin/env python3
"""Check a digest-selected saved global THP policy report without accessing the target."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

OPTIONS = {
    "enabled": ("always", "madvise", "never"),
    "defrag": ("always", "defer", "defer+madvise", "madvise", "never"),
}
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid THP report size")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc) is dict and
          doc.keys() == {"schema_version", "kind", "scope", *OPTIONS}
          and type(doc["schema_version"]) is int and doc["schema_version"] == 1
          and doc["kind"] == "transparent_hugepage_policy"
          and doc["scope"] == "global_sysfs_settings_only", "unknown THP report contract")
    observations = {}
    for key, allowed in OPTIONS.items():
        row = doc[key]
        check(type(row) is dict, "invalid THP observation")
        state = row.get("status")
        if state == "observed":
            check(row.keys() == {"status", "value"} and row["value"] in allowed,
                  "invalid selected THP option")
        else:
            check(row.keys() == {"status"} and state in WITHHELD, "invalid withheld state")
        observations[key] = row
    return {"schema_version": 1, "kind": "offline_thp_policy_check",
            "report_sha256": digest, "observations": observations, "target_verified": False,
            "allocation_assessed": False, "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"THP report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
