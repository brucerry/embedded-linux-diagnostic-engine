#!/usr/bin/env python3
"""Check saved queue topology for one independently selected Linux interface."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

WITHHELD = ("unavailable", "inaccessible", "invalid", "changed", "limit_exceeded")


def verify(raw, interface, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 16384, "invalid queue report size")
    check(type(interface) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", interface)
          and interface not in (".", ".."), "invalid interface selector")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
          and doc.get("kind") == "network_queue_topology" and doc.get("interface") == interface,
          "unsupported report or different interface")
    state = doc.get("status")
    check(type(state) is str and state in ("observed", *WITHHELD), "invalid queue state")
    base = {"schema_version", "kind", "interface", "status"}
    result = {"schema_version": 1, "kind": "offline_network_queue_check",
              "interface": interface, "status": state, "report_sha256": digest,
              "device_sampled": False, "hardware_capacity": "not_assessed"}
    if state != "observed":
        check(doc.keys() == base, "withheld topology cannot contain queues")
        return result
    fields = ("rx_queue_ids", "tx_queue_ids")
    check(doc.keys() == base | set(fields), "unexpected queue report fields")
    rows = [doc[key] for key in fields]
    check(all(type(row) is list for row in rows) and 0 < sum(map(len, rows)) <= 1024,
          "unexpected queue count")
    for key, row in zip(fields, rows):
        check(all(type(i) is int and 0 <= i < 1 << 32 for i in row)
              and all(a < b for a, b in zip(row, row[1:])), "invalid queue IDs: " + key)
        result[key] = row
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.report), args.interface, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Queue report rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
