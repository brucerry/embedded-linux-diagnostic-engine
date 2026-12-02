#!/usr/bin/env python3
"""Check a saved RAM and swap capacity report without sampling live hardware."""
import argparse
import hashlib
import hmac
import json
import re

from check_hub_evidence import check, parse, read_bounded

MAX_BYTES = 8192
GAUGES = {
    "memory_total_bytes", "memory_available_bytes", "swap_total_bytes",
    "swap_free_bytes", "swap_cached_bytes", "zswap_physical_bytes",
    "zswap_original_bytes",
}
WITHHELD = ("unavailable", "invalid", "inaccessible")


def verify(raw, expected_sha256=None):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "invalid memory capacity size")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None:
        check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
              "invalid selected SHA-256")
        check(hmac.compare_digest(digest, expected_sha256), "memory capacity SHA-256 mismatch")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "scope", "pressure", "fields"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "memory_capacity" and report["scope"] == "procfs_meminfo"
          and report["pressure"] == "not_assessed", "unexpected memory capacity contract")
    fields = report["fields"]
    check(type(fields) is dict and fields.keys() == GAUGES, "incorrect gauge set")
    for name, field in fields.items():
        check(type(field) is dict and type(field.get("status")) is str, f"{name}: invalid status")
        if field["status"] == "observed":
            value = field.get("value")
            check(field.keys() == {"status", "value"} and type(value) is str
                  and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
                  and int(value) <= (1 << 64) - 1 and int(value) % 1024 == 0,
                  f"{name}: invalid byte gauge")
        else:
            check(field.keys() == {"status"} and field["status"] in WITHHELD,
                  f"{name}: invalid withheld gauge")
    return {"schema_version": 1, "kind": "offline_memory_capacity_check", "fields": fields,
            "report_sha256": digest, "digest_selection": "matched" if expected_sha256 else "unbound",
            "pressure": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256")
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=MAX_BYTES), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Memory capacity report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
