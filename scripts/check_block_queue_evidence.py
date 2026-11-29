#!/usr/bin/env python3
"""Verify a saved block queue profile without opening the selected device."""
import argparse
import hashlib
import json
import re

from check_block_stats_evidence import valid_device
from check_hub_evidence import check, parse, read_bounded

SIZE_FIELDS = ("logical_block_size", "physical_block_size", "minimum_io_size", "optimal_io_size")
WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid block queue report size")
    check(valid_device(device), "invalid selected block device")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
          and digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    base = {"schema_version", "kind", "scope", "device", "status"}
    check(type(doc) is dict and type(doc.get("schema_version")) is int
          and doc["schema_version"] == 1 and doc.get("kind") == "block_queue_profile"
          and doc.get("scope") == "selected_queue_attributes_only" and doc.get("device") == device,
          "wrong block queue report scope or device")
    status = doc.get("status")
    observations = {}
    if status == "observed":
        check(doc.keys() == base | set(SIZE_FIELDS) | {"rotational"}, "incorrect queue profile fields")
        for name in (*SIZE_FIELDS, "rotational"):
            item = doc[name]
            check(type(item) is dict and type(item.get("status")) is str, "invalid queue field state")
            if item["status"] == "observed":
                if name == "rotational":
                    check(item.keys() == {"status", "value"} and type(item["value"]) is bool,
                          "invalid rotational flag")
                else:
                    check(item.keys() == {"status", "bytes"} and type(item["bytes"]) is str
                          and re.fullmatch(r"[1-9][0-9]{0,19}", item["bytes"])
                          and int(item["bytes"]) < 2**64, "invalid observed I/O size")
            else:
                check(item.keys() == {"status"} and item["status"] in WITHHELD, "invalid withheld queue field")
            observations[name] = item
    else:
        check(doc.keys() == base and status in (*WITHHELD, "changed"), "invalid queue report state")
    return {"schema_version": 1, "kind": "offline_block_queue_check", "device": device,
            "status": status, "report_sha256": digest, "observations": observations,
            "media_type": "not_assessed", "throughput": "not_assessed",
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
        cli.exit(1, f"Block queue report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
