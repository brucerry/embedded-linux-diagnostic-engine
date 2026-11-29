#!/usr/bin/env python3
"""Validate a selected, saved block-layer counter snapshot without device access."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

FIELDS = (
    "reads_completed", "reads_merged", "read_sectors_512", "read_ms",
    "writes_completed", "writes_merged", "written_sectors_512", "write_ms",
    "in_flight", "io_active_ms", "weighted_io_ms",
    "discards_completed", "discards_merged", "discarded_sectors_512", "discard_ms",
    "flushes_completed", "flush_ms",
)


def valid_device(name):
    return type(name) is str and len(name) <= 32 and re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}", name) is not None


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid block stats report size")
    check(valid_device(device), "invalid selected block device")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    base = {"schema_version", "kind", "device", "scope", "status"}
    check(type(doc) is dict and type(doc.get("schema_version")) is int
          and doc["schema_version"] == 1 and doc.get("kind") == "block_io_counters"
          and doc.get("scope") == "block_layer_counters_only" and doc.get("device") == device,
          "wrong block stats scope or device")
    status = doc.get("status")
    obs = {}
    count = None
    if status == "observed":
        check(doc.keys() == base | {"field_count", "counters", "throughput_measured"}
              and doc["throughput_measured"] is False, "unexpected block stats report fields")
        count = doc["field_count"]
        obs = doc["counters"]
        check(type(count) is int and count in (11, 15, 17), "unsupported block stats counter layout")
        check(type(obs) is dict and obs.keys() == set(FIELDS[:count]),
              "counters do not match the declared layout")
        for value in obs.values():
            check(type(value) is str and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
                  and int(value) < 2**64, "invalid block counter")
    else:
        check(doc.keys() == base and status in ("unavailable", "inaccessible", "invalid", "changed"),
              "invalid block stats state")
    return {"schema_version": 1, "kind": "offline_block_io_check", "device": device,
            "status": status, "field_count": count, "counters": obs,
            "report_sha256": digest, "throughput_measured": False,
            "hardware_identity": "not_verified"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.device, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Block stats report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
