#!/usr/bin/env python3
"""Verify a saved selected network queue mask report without contacting a device."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded, valid_nic_interface

LIMIT = 64 * 1024
QUEUE = re.compile(r"(rx|tx)-(0|[1-9][0-9]{0,9})")
WITHHELD = ("unavailable", "inaccessible", "invalid", "limit_exceeded")


def queue_selector(queue):
    selected = QUEUE.fullmatch(queue) if type(queue) is str else None
    return selected if selected is not None and int(selected[2]) < (1 << 32) else None


def verify(raw, interface, queue, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid queue steering report size")
    selected = queue_selector(queue)
    check(valid_nic_interface(interface) and selected is not None,
          "invalid queue selection")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256,
          "queue steering report differs from selected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "interface", "queue", "scope", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "network_queue_steering" and report["scope"] == "explicit_queue_only"
          and report["interface"] == interface and report["queue"] == queue,
          "queue steering selection or scope differs")
    result = report["result"]
    check(type(result) is dict, "invalid queue steering result")
    if result.get("status") == "observed":
        expected = ["rps_cpu_indices"] if selected[1] == "rx" else ["xps_cpu_indices", "xps_rx_queue_indices"]
        check(result.keys() == {"status", *expected}, "invalid mask fields for queue direction")
        for key in expected:
            field = result[key]
            check(type(field) is dict, "invalid queue mask result")
            if field.get("status") == "observed":
                check(field.keys() == {"status", "indices"} and type(field["indices"]) is list
                      and len(field["indices"]) <= 4096, "invalid queue mask indices")
                last = -1
                for n in field["indices"]:
                    check(type(n) is int and last < n < 4096, "invalid or unsorted queue mask index")
                    last = n
            else:
                check(field.keys() == {"status"} and field.get("status") in WITHHELD,
                      "invalid withheld mask result")
    else:
        check(result.keys() == {"status"} and result.get("status") in WITHHELD + ("changed",),
              "invalid withheld queue result")
    return {"schema_version": 1, "kind": "offline_network_queue_steering_check",
            "interface": interface, "queue": queue, "report_sha256": digest,
            "result": result, "hardware_identity": "not_verified", "traffic_steering": "not_assessed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--interface", required=True)
    parser.add_argument("--queue", required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        receipt = verify(read_bounded(args.report, max_bytes=LIMIT), args.interface, args.queue,
                         args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"Queue steering evidence rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
