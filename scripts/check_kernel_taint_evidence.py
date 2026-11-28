#!/usr/bin/env python3
"""Verify the raw mask and bit positions in a saved Engine kernel taint record."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

FIELDS = {"schema_version", "kind", "status"}
DOCUMENTED_BITS = 20  # Engine schema v1; not a statement of the target kernel's version.


def verify(raw, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid kernel taint evidence size")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    check(hashlib.sha256(raw).hexdigest() == expected_sha256, "evidence differs from selected SHA-256")
    d = parse(raw)
    check(type(d.get("schema_version")) is int and d["schema_version"] == 1
          and d.get("kind") == "kernel_taint", "unsupported kernel taint report")
    status = d.get("status")
    witness = None
    if status == "observed":
        check(d.keys() == FIELDS | {"mask", "documented_set_bits", "unmapped_set_bits"},
              "unexpected observed taint fields")
        mask = d["mask"]
        check(type(mask) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", mask)
              and int(mask) < 1 << 64, "invalid taint mask")
        bits = [n for n in range(64) if (int(mask) >> n) & 1]
        for key, concrete in (("documented_set_bits", [n for n in bits if n < DOCUMENTED_BITS]),
                              ("unmapped_set_bits", [n for n in bits if n >= DOCUMENTED_BITS])):
            check(type(d[key]) is list and all(type(n) is int for n in d[key])
                  and d[key] == concrete, "taint bit positions disagree with mask")
        witness = {key: d[key] for key in ("mask", "documented_set_bits", "unmapped_set_bits")}
    else:
        check(type(status) is str and status in ("unavailable", "inaccessible", "invalid")
              and d.keys() == FIELDS, "invalid withheld taint")
    return {"schema_version": 1, "kind": "offline_kernel_taint_check", "status": status,
            "observation": witness, "report_sha256": expected_sha256,
            "root_cause": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Kernel taint report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
