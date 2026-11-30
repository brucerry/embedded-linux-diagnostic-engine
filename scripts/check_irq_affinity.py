#!/usr/bin/env python3
"""Validate one saved, explicitly selected IRQ affinity report without device I/O."""
import argparse
import hashlib
import json

from check_hub_evidence import check, parse, read_bounded

LIMIT = 240 * 1024
MAX_IRQ = (1 << 31) - 1
MAX_CPUS = 8192
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, irq, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid IRQ affinity report size")
    check(type(irq) is int and 0 <= irq <= MAX_IRQ, "invalid selected IRQ")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256, "IRQ report differs from selected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "irq", "scope", "sample_relation", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_irq_affinity" and report["scope"] == "explicit_irq_only"
          and report["sample_relation"] == "separate_reads"
          and type(report["irq"]) is int and report["irq"] == irq, "invalid IRQ report selection or scope")
    result = report["result"]
    check(type(result) is dict, "invalid IRQ report result")
    status = result.get("status")
    if status == "observed":
        check(result.keys() == {"status", "requested", "effective"}, "invalid IRQ fields")
        for field in ("requested", "effective"):
            row = result[field]
            check(type(row) is dict, "invalid IRQ list")
            if row.get("status") == "observed":
                cpus = row.get("cpus")
                check(row.keys() == {"status", "cpus"} and type(cpus) is list and len(cpus) <= MAX_CPUS
                      and all(type(cpu) is int and 0 <= cpu < 2**32 for cpu in cpus)
                      and all(a < b for a, b in zip(cpus, cpus[1:])), "invalid observed IRQ CPU list")
            else:
                check(row.keys() == {"status"} and row.get("status") in WITHHELD, "invalid withheld IRQ list")
    else:
        check(result.keys() == {"status"} and status in WITHHELD+("irq_entry_changed",), "invalid IRQ refusal")
    return {"schema_version": 1, "kind": "offline_irq_affinity_check", "irq": irq,
            "report_sha256": digest, "result": result, "kernel_identity": "not_verified",
            "routing_health": "not_assessed", "sample_relation": "separate_reads"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--irq", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.irq, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"IRQ affinity evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
