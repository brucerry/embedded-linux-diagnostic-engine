#!/usr/bin/env python3
"""Verify a saved kernel PCI D3cold policy bit without sampling the device."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

MAX_REPORT = 2048
WITHHELD = ("unavailable", "inaccessible", "invalid", "changed")
SCOPE = "kernel_policy_bit_only"


def verify(raw, device, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected a bounded PCI report")
    check(type(device) is str and PCI_BDF.fullmatch(device), "expected a canonical PCI BDF")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == {"schema_version", "kind", "device", "scope", "policy", "power_state",
                         "power_draw", "state_change"}, "invalid PCI report fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "pci_d3cold_policy" and row["device"] == device
          and row["scope"] == SCOPE and row["power_state"] == "not_assessed"
          and row["power_draw"] == "not_assessed"
          and row["state_change"] == "none", "unsupported or differently selected PCI D3cold policy report")
    state = row["policy"]
    check(type(state) is dict and type(state.get("status")) is str, "invalid PCI D3cold policy")
    status = state["status"]
    allowed = state.get("allowed")
    if status == "observed":
        check(state.keys() == {"status", "allowed"} and type(allowed) is bool,
              "invalid policy bit")
    else:
        check(state.keys() == {"status"} and status in WITHHELD, "invalid withheld policy")
    return {"schema_version": 1, "kind": "offline_pci_d3cold_policy_check", "device": device,
            "report_sha256": digest, "status": status, "allowed": allowed,
            "scope": SCOPE, "power_state": "not_assessed", "power_draw": "not_assessed", "device_sampled": False,
            "hardware_identity": "not_verified", "state_change": "none"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--device", required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report, max_bytes=MAX_REPORT),
                                args.device, args.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"PCI D3cold policy rejected: {exc}\n")


if __name__ == "__main__":
    main()
