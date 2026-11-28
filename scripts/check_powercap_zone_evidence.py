#!/usr/bin/env python3
"""Check one selected zone in a saved, read-only Engine inventory."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

NUMBER = r"(?:0|[1-9][0-9]{0,6})"
ZONE = re.compile(rf"[a-zA-Z0-9][a-zA-Z0-9_-]*(?::{NUMBER}){{1,4}}")
METRICS = ("energy_microjoules", "max_energy_range_microjoules",
           "power_microwatts", "max_power_range_microwatts")
WITHHELD = ("unavailable", "inaccessible", "invalid")


def zone_valid(zone):
    return type(zone) is str and len(zone) <= 96 and ZONE.fullmatch(zone) is not None


def verify(raw, zone, expected_sha256):
    check(zone_valid(zone), "invalid selected powercap zone")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase inventory SHA-256")
    sha = hashlib.sha256(raw).hexdigest()
    check(sha == expected_sha256, "inventory differs from selected SHA-256")
    inventory = parse(raw)
    check(type(inventory.get("schema_version")) is int and inventory["schema_version"] == 1,
          "unsupported inventory schema")
    powercap = inventory.get("powercap")
    check(type(powercap) is dict and powercap.keys() == {"status", "zones"},
          "inventory has no supported powercap report")
    state, rows = powercap["status"], powercap["zones"]
    check(type(state) is str and state in ("observed", "truncated", "no_zones", *WITHHELD)
          and type(rows) is list and len(rows) <= 32, "invalid powercap inventory")
    check(state == "truncated" or bool(rows) == (state == "observed"),
          "inconsistent powercap inventory")
    by_zone = {}
    for row in rows:
        check(type(row) is dict and row.keys() == {"zone", "name", *METRICS}
              and zone_valid(row["zone"]) and row["zone"] not in by_zone,
              "invalid or duplicate powercap zone")
        for key in ("name", *METRICS):
            obs = row[key]
            check(type(obs) is dict and type(obs.get("status")) is str, "invalid powercap observation")
            if obs["status"] in WITHHELD:
                check(obs.keys() == {"status"}, "withheld powercap observation has a value")
            else:
                value = obs.get("value")
                check(obs["status"] == "observed" and obs.keys() == {"status", "value"}
                      and type(value) is str, "invalid observed powercap value")
                if key == "name":
                    check(0 < len(value.encode("utf-8")) <= 256
                          and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value),
                          "invalid powercap label")
                else:
                    check(re.fullmatch(r"0|[1-9][0-9]{0,19}", value) and int(value) <= (1 << 64) - 1,
                          "invalid powercap counter")
        by_zone[row["zone"]] = row
    selected = by_zone.get(zone)
    return {"schema_version": 1, "kind": "offline_powercap_zone_check", "zone": zone,
            "inventory_status": state, "status": "returned" if selected is not None else "not_returned",
            "observation": selected, "inventory_sha256": sha, "power_health": "not_assessed",
            "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--inventory", required=True)
    cli.add_argument("--zone", required=True)
    cli.add_argument("--expected-sha256", required=True)
    a = cli.parse_args()
    try:
        result = verify(read_bounded(a.inventory), a.zone, a.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Powercap inventory rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
