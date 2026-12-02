#!/usr/bin/env python3
"""Validate saved bytes from a bounded in-process PCI runtime-PM window."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import PCI_BDF, check, parse, read_bounded

MAX_REPORT = 8192
MAX_WAIT_MS = 2000
FIELDS = ("runtime_active_delta", "runtime_suspended_delta")
WITHHELD = {
    ("unavailable", "registration_unavailable"),
    ("inaccessible", "registration_unavailable"),
    ("invalid", "registration_unavailable"),
    ("changed", "registration_unavailable"),
    ("changed", "registration_changed"),
    ("not_comparable", "boot_identity_unavailable"),
    ("not_comparable", "boot_identity_changed_or_unavailable"),
    ("not_comparable", "sample_interval_out_of_bounds"),
}


def verify(raw, device, wait_ms, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded window evidence")
    check(type(device) is str and PCI_BDF.fullmatch(device), "expected a canonical PCIe BDF")
    check(type(wait_ms) is int and 1 <= wait_ms <= MAX_WAIT_MS, "expected a bounded sample delay")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    evidence = parse(raw)
    check(type(evidence.get("schema_version")) is int and evidence["schema_version"] == 1
          and evidence.get("kind") == "pcie_runtime_pm_window"
          and evidence.get("device") == device, "unsupported or differently selected runtime-PM window")
    status = evidence.get("status")
    check(type(status) is str, "invalid window status")
    base = {"schema_version", "kind", "device", "status"}
    validated = {}
    if status == "observed":
        check(evidence.keys() == base | {"sample_relation", "registration", "requested_wait_ms",
                                         "elapsed_ms", "counter_unit", *FIELDS}
              and evidence["sample_relation"] == "separate_reads"
              and evidence["registration"] == "same_pinned_registration"
              and evidence["counter_unit"] == "milliseconds", "invalid runtime-PM window fields")
        delay, elapsed = evidence["requested_wait_ms"], evidence["elapsed_ms"]
        check(type(delay) is int and delay == wait_ms and type(elapsed) is int
              and delay <= elapsed <= delay + 500, "runtime-PM sample delay or elapsed mismatch")
        deltas = {}
        for key in FIELDS:
            row = evidence[key]
            check(type(row) is dict, "invalid window delta")
            if row.get("status") == "observed":
                value = row.get("value")
                check(row.keys() == {"status", "value"} and type(value) is str
                      and re.fullmatch(r"0|[1-9][0-9]{0,19}", value) and int(value) <= (1 << 64) - 1,
                      "invalid runtime-PM window counter")
            else:
                check(row.keys() == {"status", "reason"} and row["status"] == "not_comparable"
                      and row["reason"] in ("counter_decreased", "sample_not_observed"),
                      "invalid withheld delta")
            deltas[key] = row
        validated = {"reported_wait_ms": delay, "reported_elapsed_ms": elapsed,
                     "registration_reported": "same_pinned_registration",
                     "counter_unit": "milliseconds", "sample_relation": "separate_reads", "deltas": deltas}
    else:
        why = evidence.get("reason")
        check(evidence.keys() == base | {"reason"} and type(why) is str
              and (status, why) in WITHHELD, "invalid withheld window")
        validated = {"reason": why, "reported_wait_ms": None, "reported_elapsed_ms": None, "deltas": {}}
    return {"schema_version": 1, "kind": "offline_pcie_runtime_pm_window_check", "device": device,
            "status": status, "report_sha256": digest, "digest_selection": "matched",
            "device_sampled": False, "hardware_identity": "not_verified",
            "physical_power_state": "not_assessed", "energy": "not_assessed", **validated}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--sample-ms", required=True, type=int)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=MAX_REPORT),
                        args.device, args.sample_ms, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"PCIe runtime-PM window rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
