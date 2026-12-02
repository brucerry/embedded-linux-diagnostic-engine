#!/usr/bin/env python3
"""Verify saved legacy EDAC scrub-rate bytes without accessing the controller."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

MAX_REPORT = 2048
SCOPE = "legacy_controller_attribute_only"
UNIT = "bytes_per_second"
CONTROLLER = re.compile(r"mc(?:0|[1-9][0-9]{0,6})")
UNOBSERVED = ("unavailable", "inaccessible", "invalid", "changed", "kernel_reports_unavailable")


def verify(raw, controller, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= MAX_REPORT, "expected bounded EDAC report")
    check(type(controller) is str and CONTROLLER.fullmatch(controller), "expected explicit EDAC controller")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected an independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == {"schema_version", "kind", "controller", "scope", "unit", "rate",
                         "scrub_coverage", "state_change"}, "invalid EDAC report fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and row["kind"] == "edac_scrub_rate" and row["controller"] == controller
          and row["scope"] == SCOPE and row["unit"] == UNIT and row["scrub_coverage"] == "not_assessed"
          and row["state_change"] == "none", "unsupported or differently selected EDAC report")
    rate = row["rate"]
    check(type(rate) is dict and type(rate.get("status")) is str, "invalid EDAC rate status")
    status, value = rate["status"], rate.get("value")
    if status == "observed":
        check(rate.keys() == {"status", "value"} and type(value) is str
              and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
              and int(value) <= (1 << 64) - 1, "invalid unsigned EDAC rate")
    else:
        check(rate.keys() == {"status"} and status in UNOBSERVED, "invalid withheld EDAC rate")
    return {"schema_version": 1, "kind": "offline_edac_scrub_rate_check", "controller": controller,
            "report_sha256": digest, "status": status, "value": value, "unit": UNIT,
            "scope": SCOPE, "scrub_coverage": "not_assessed", "state_change": "none",
            "device_sampled": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", required=True)
    p.add_argument("--controller", required=True)
    p.add_argument("--expected-sha256", required=True)
    a = p.parse_args()
    try:
        print(json.dumps(verify(read_bounded(a.report, max_bytes=MAX_REPORT), a.controller,
                                a.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(1, f"EDAC scrub rate rejected: {exc}\n")


if __name__ == "__main__":
    main()
