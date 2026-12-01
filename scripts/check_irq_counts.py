#!/usr/bin/env python3
"""Validate a saved Linux IRQ-count snapshot, not hardware or IRQ ownership."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_irq_affinity import MAX_IRQ

LIMIT = 256 * 1024
MAX_CPU_COLUMNS = 4096
U64_DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,19})")


def verify(raw, irq, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid IRQ count report size")
    check(type(irq) is int and 0 <= irq <= MAX_IRQ, "invalid selected IRQ")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256,
          "IRQ count report differs from selected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "irq", "scope", "sample_relation", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_irq_counts" and report["scope"] == "explicit_irq_only"
          and report["sample_relation"] == "single_proc_read" and type(report["irq"]) is int
          and report["irq"] == irq, "invalid IRQ selection or count scope")
    result = report["result"]
    check(type(result) is dict, "invalid IRQ count result")
    status = result.get("status")
    if status == "observed":
        check(result.keys() == {"status", "cpus"} and type(result["cpus"]) is list
              and 1 <= len(result["cpus"]) <= MAX_CPU_COLUMNS, "invalid CPU count rows")
        last = -1
        for row in result["cpus"]:
            check(type(row) is dict and row.keys() == {"cpu", "count"}
                  and type(row["cpu"]) is int and last < row["cpu"] <= (1 << 32) - 1
                  and type(row["count"]) is str and U64_DECIMAL.fullmatch(row["count"])
                  and int(row["count"]) <= (1 << 64) - 1, "invalid CPU count row")
            last = row["cpu"]
    else:
        check(result.keys() == {"status"}
              and status in ("unavailable", "inaccessible", "invalid", "limit_exceeded"),
              "invalid withheld IRQ count result")
    return {"schema_version": 1, "kind": "offline_irq_counts_check", "irq": irq,
            "report_sha256": digest, "result": result, "kernel_identity": "not_verified",
            "device_attribution": "not_assessed", "rate": "not_calculated"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--irq", type=int, required=True)
    args = parser.parse_args()
    try:
        receipt = verify(read_bounded(args.report, max_bytes=LIMIT), args.irq, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"IRQ count evidence rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
