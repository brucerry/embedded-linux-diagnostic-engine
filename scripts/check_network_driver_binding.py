#!/usr/bin/env python3
"""Validate saved NIC binding evidence against an independently selected interface and digest."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

WITHHELD = ("unavailable", "inaccessible", "invalid", "changed", "no_backing_device", "unsupported_bus")
BUSES = ("pci", "platform", "usb", "virtio", "auxiliary", "sdio")


def label(value, size):
    return (type(value) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1," + str(size) + "}", value)
            and value not in (".", ".."))


def verify(raw, interface, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= 4096, "invalid binding report size")
    check(label(interface, 15), "invalid interface selector")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
          and doc.get("kind") == "network_driver_binding" and doc.get("interface") == interface,
          "unsupported report or different interface")
    state = doc.get("status")
    check(state in (*WITHHELD, "observed"), "invalid observation status")
    base = {"schema_version", "kind", "interface", "status"}
    result = {"schema_version": 1, "kind": "offline_network_driver_binding_check",
              "interface": interface, "status": state, "report_sha256": digest,
              "device_sampled": False, "firmware": "not_assessed"}
    if state != "observed":
        check(doc.keys() == base, "withheld observation cannot contain a binding")
        return result
    check(doc.keys() == base | {"bus", "driver_binding"} and doc["bus"] in BUSES,
          "invalid bus or observation fields")
    binding = doc["driver_binding"]
    check(type(binding) is dict, "invalid binding object")
    if binding.get("status") == "bound":
        check(binding.keys() == {"status", "driver", "module"} and label(binding["driver"], 128),
              "invalid bound driver")
        module = binding["module"]
        check(type(module) is dict, "invalid module object")
        if module.get("status") == "observed":
            check(module.keys() == {"status", "value"} and label(module["value"], 128),
                  "invalid observed module")
        else:
            check(module.keys() == {"status"} and module["status"] in ("unavailable", "inaccessible", "invalid"),
                  "invalid withheld module")
    else:
        check(binding.keys() == {"status"} and binding["status"] in ("unbound", "inaccessible", "invalid", "changed"),
              "invalid withheld binding")
    result.update(bus=doc["bus"], driver_binding=binding)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.interface, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Driver binding report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
