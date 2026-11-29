#!/usr/bin/env python3
"""Validate saved I2C adapter metadata without accessing the bus."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

WITHHELD = ("unavailable", "inaccessible", "invalid")


def verify(raw, bus, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid report size")
    check(type(bus) is int and 0 <= bus < 2**32, "expected a logical bus number")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    row = parse(raw)
    check(type(row) is dict and type(row.get("schema_version")) is int
          and row["schema_version"] == 1 and row.get("kind") == "i2c_adapter_label"
          and row.get("scope") == "logical_adapter_metadata_only"
          and type(row.get("bus")) is int and row["bus"] == bus, "wrong I2C contract or bus")
    status = row.get("status")
    check(status in ("observed", "changed", *WITHHELD), "unknown adapter state")
    base = {"schema_version", "kind", "bus", "scope", "status"}
    out = {"schema_version": 1, "kind": "offline_i2c_adapter_check", "bus": bus,
           "status": status, "report_sha256": digest, "bus_probed": False,
           "device_identity_verified": False}
    if status != "observed":
        check(row.keys() == base, "withheld adapter cannot have a label")
        return out
    check(row.keys() == base | {"name"} and type(row["name"]) is dict, "invalid label shape")
    name = row["name"]
    state = name.get("status")
    if state == "observed":
        value = name.get("value")
        check(name.keys() == {"status", "value"} and type(value) is str and 0 < len(value) <= 128
              and value == value.strip() and all(32 <= ord(c) <= 126 for c in value), "invalid label")
    else:
        check(name.keys() == {"status"} and state in WITHHELD, "invalid withheld label")
    out["name"] = name
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--bus", type=int, required=True)
    cli.add_argument("--expected-sha256", required=True)
    opts = cli.parse_args()
    try:
        receipt = verify(read_bounded(opts.report), opts.bus, opts.expected_sha256)
    except (ValueError, OSError, RecursionError) as exc:
        cli.exit(1, f"I2C adapter report rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
