#!/usr/bin/env python3
"""Validate digest-selected saved HugeTLB pool counters without accessing the target."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

FIELDS = frozenset(("nr_hugepages", "free_hugepages", "resv_hugepages", "surplus_hugepages"))
WITHHELD = ("unavailable", "inaccessible", "invalid")
MAX_REPORT_BYTES = 4096


def verify(raw, size_kib, expected_sha256):
    check(type(size_kib) is int and 1 <= size_kib <= 1 << 30
          and size_kib & (size_kib - 1) == 0, "invalid HugeTLB page-size selector")
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT_BYTES, "invalid report size")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
          and doc.get("kind") == "hugetlb_pool"
          and type(doc.get("size_kib")) is int and doc["size_kib"] == size_kib,
          "unsupported report or different pool size")
    status = doc.get("status")
    base = {"schema_version", "kind", "size_kib", "status"}
    result = {"schema_version": 1, "kind": "offline_hugetlb_pool_check",
              "size_kib": size_kib, "status": status, "report_sha256": digest,
              "device_sampled": False, "allocation_assessed": False,
              "atomic_snapshot": False}
    if status != "observed":
        check(status in (*WITHHELD, "changed") and doc.keys() == base,
              "invalid withheld report or unexpected counters")
        return result
    check(doc.keys() == base | {"counters"}, "unexpected pool report fields")
    counters = doc["counters"]
    check(type(counters) is dict and counters.keys() == FIELDS, "unexpected pool counters")
    for field in FIELDS:
        row = counters[field]
        check(type(row) is dict, "invalid counter observation")
        if row.get("status") == "observed":
            value = row.get("value")
            check(row.keys() == {"status", "value"} and type(value) is str
                  and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
                  and int(value) <= (1 << 64) - 1, "invalid unsigned counter value")
        else:
            check(row.keys() == {"status"} and row.get("status") in WITHHELD,
                  "withheld counter cannot contain a value")
    result["counters"] = counters
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--size-kib", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=MAX_REPORT_BYTES),
                        args.size_kib, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"HugeTLB pool evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
