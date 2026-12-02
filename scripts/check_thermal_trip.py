#!/usr/bin/env python3
"""Verify a saved Linux thermal trip observation without sampling hardware."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
ZONE = re.compile(r"thermal_zone(?:0|[1-9][0-9]{0,6})")
WITHHELD = ("unavailable", "inaccessible", "invalid")
FIELDS = ("type", "temperature_millicelsius", "hysteresis_millicelsius")


def verify(raw, zone, trip, expected_sha256):
    check(type(zone) is str and ZONE.fullmatch(zone) and type(trip) is int and 0 <= trip <= 4095,
          "invalid selected thermal zone or trip")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded thermal trip report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    mandatory = {"schema_version", "kind", "zone", "trip", "scope", "sample_relation", "state_change", "status"}
    status = row.get("status")
    observed = status == "zone_observed"
    check(row.keys() == mandatory | (set(FIELDS) if observed else set()), "invalid thermal trip fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "linux_thermal_trip" and row["zone"] == zone
          and type(row["trip"]) is int and row["trip"] == trip
          and row["scope"] == "kernel_trip_attributes_only" and row["sample_relation"] == "separate_reads"
          and row["state_change"] == "none", "unsupported or differently selected thermal trip report")
    check(observed or status in (*WITHHELD, "changed"), "invalid zone status")
    result = {"status": status}
    if observed:
        for name in FIELDS:
            field = row[name]
            check(type(field) is dict, "invalid trip attribute")
            if field.get("status") == "observed":
                v = field.get("value")
                check(field.keys() == {"status", "value"} and type(v) is str, "invalid thermal trip value")
                if name == "type":
                    check(0 < len(v) <= 128 and v == v.strip()
                          and all(" " <= ch <= "~" for ch in v), "invalid trip type")
                else:
                    check(re.fullmatch(r"0|-?[1-9][0-9]{0,9}", v) and -2147483648 <= int(v) <= 2147483647,
                          "invalid signed millidegrees")
                    check(name != "temperature_millicelsius" or v != "-274000",
                          "kernel invalid temperature is not an observed threshold")
            else:
                check(field.keys() == {"status"} and field["status"] in WITHHELD, "invalid withheld trip attribute")
            result[name] = field
    return {"schema_version": 1, "kind": "offline_thermal_trip_check", "zone": zone, "trip": trip,
            "report_sha256": digest, "scope": row["scope"], "sample_relation": row["sample_relation"],
            "state_change": "none", "host_sampled": False, "result": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--zone", required=True)
    cli.add_argument("--trip", type=int, required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report, max_bytes=LIMIT), args.zone, args.trip,
                                args.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Thermal trip report rejected: {exc}\n")


if __name__ == "__main__":
    main()
