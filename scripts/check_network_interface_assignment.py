#!/usr/bin/env python3
"""Verify saved interface assignment labels evidence for one independently selected interface."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LABELS = {
    "name_assignment": {"kernel_enumerated", "kernel_predictable", "userspace_named", "renamed"},
    "address_assignment": {"permanent", "random", "inherited_from_device", "explicitly_set"},
}
FIELDS = tuple(LABELS)
NO_VALUE = ("unavailable", "inaccessible", "invalid")
REPORT_BOUND = 4096


def verify(raw, interface, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= REPORT_BOUND, "invalid report size")
    check(type(interface) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", interface)
          and interface not in (".", ".."), "invalid interface selector")
    check(type(expected_sha256) is str and re.fullmatch("[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    check(type(doc.get("schema_version")) is int and doc["schema_version"] == 1
          and doc.get("kind") == "network_interface_assignment" and doc.get("interface") == interface,
          "unsupported report or different interface")
    state = doc.get("status")
    check(state in ("observed", *NO_VALUE, "changed", "identity_unavailable"),
          "unexpected observation status")
    result = {"schema_version": 1, "kind": "offline_network_interface_assignment_check",
              "interface": interface, "status": state, "report_sha256": digest,
              "device_sampled": False, "address_captured": False}
    base = {"schema_version", "kind", "interface", "status"}
    if state != "observed":
        check(doc.keys() == base, "withheld report cannot contain assignment labels")
        return result
    check(doc.keys() == base | {"sample_relation", *FIELDS}
          and doc["sample_relation"] == "separate_reads", "unexpected sample relation or fields")
    result["sample_relation"] = "separate_reads"
    for name in FIELDS:
        field = doc[name]
        check(type(field) is dict, "assignment must be an object")
        if field.get("status") == "observed":
            value = field.get("value")
            check(field.keys() == {"status", "value"} and type(value) is str
                  and value in LABELS[name],
                  "assignment must match an allowed label for its field")
        else:
            check(field.keys() == {"status"} and field.get("status") in NO_VALUE,
                  "unavailable assignment cannot contain a value")
        result[name] = field
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--interface", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        receipt = verify(read_bounded(args.report, max_bytes=REPORT_BOUND),
                         args.interface, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Interface assignment evidence rejected: {exc}\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
