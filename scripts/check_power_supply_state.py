#!/usr/bin/env python3
"""Verify a selected Linux power-supply observation without querying hardware."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")
LABEL = re.compile(r"[A-Za-z0-9 _-]{1,128}")
WITHHELD = ("unavailable", "inaccessible", "invalid")
BASE = {"schema_version", "kind", "supply", "scope", "sample_relation", "state_change", "status"}
VALUES = {
    "type": lambda v: type(v) is str and v == v.strip() and LABEL.fullmatch(v),
    "online_code": lambda v: type(v) is int and v in (0, 1, 2),
    "present": lambda v: type(v) is bool,
}


def verify(raw, selected, expected_sha256):
    check(type(selected) is str and NAME.fullmatch(selected), "invalid selected power supply")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded power supply report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    status = row.get("status")
    present = status == "supply_observed"
    check(row.keys() == BASE | (set(VALUES) if present else set()), "invalid power supply fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "linux_power_supply_presence" and row["supply"] == selected
          and row["scope"] == "selected_sysfs_status_only"
          and row["sample_relation"] == "separate_reads" and row["state_change"] == "none",
          "unsupported or differently selected power supply report")
    check(present or status in (*WITHHELD, "changed"), "invalid power supply status")
    result = {"status": status}
    if present:
        for key, accepts in VALUES.items():
            data = row[key]
            check(type(data) is dict, "invalid supply attribute")
            if data.get("status") == "observed":
                check(data.keys() == {"value", "status"} and accepts(data["value"]),
                      "invalid observed supply attribute")
            else:
                check(data.keys() == {"status"} and data["status"] in WITHHELD,
                      "invalid withheld supply attribute")
            result[key] = data
    return {"schema_version": 1, "kind": "offline_power_supply_state_check",
            "supply": selected, "report_sha256": digest, "scope": row["scope"],
            "sample_relation": "separate_reads", "state_change": "none",
            "host_sampled": False, "result": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--supply", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        out = verify(read_bounded(args.report, max_bytes=LIMIT), args.supply, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Power supply report rejected: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
