#!/usr/bin/env python3
"""Read independently selected saved Redfish PSU metrics without contacting a BMC."""
import argparse
from decimal import DecimalException
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_redfish_system_capture import ID, CAP
from check_redfish_temperature_capture import isolated_reading

TYPE = re.compile(r"#PowerSupplyMetrics\.v1_[0-9]{1,3}_[0-9]{1,3}\.PowerSupplyMetrics")


def decode(raw, metric_id, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= CAP, "invalid PSU metrics capture size")
    check(type(metric_id) is str and ID.fullmatch(metric_id), "invalid selected PSU metrics ID")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and re.fullmatch("[0-9a-f]{64}", expected_sha256)
          and digest == expected_sha256, "capture differs from expected SHA-256")
    try:
        q = parse(raw)
    except DecimalException as exc:
        raise ValueError("invalid Redfish decimal") from exc
    check(type(q.get("@odata.type")) is str and TYPE.fullmatch(q["@odata.type"]),
          "expected versioned Redfish PowerSupplyMetrics")
    check(q.get("Id") == metric_id, "capture differs from selected PSU metrics ID")

    def reading(name):
        node = q.get(name)
        if node is None:
            return {"status": "unavailable"}
        if type(node) is not dict:
            return {"status": "invalid"}
        return isolated_reading({"ReadingType": "Power", "ReadingUnits": "W",
                                 "Reading": node.get("Reading")}, "Power", ("W",), "value_watts")

    return {"schema_version": 1, "kind": "redfish_saved_psu_metrics", "metrics_id": metric_id,
            "capture_sha256": digest, "input_power": reading("InputPowerWatts"),
            "output_power": reading("OutputPowerWatts"), "efficiency": "not_assessed",
            "physical_identity": "not_verified", "simultaneity": "not_established",
            "live_request": "not_performed", "actions_performed": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "metrics-id", "expected-sha256"):
        p.add_argument("--" + name, required=True)
    a = p.parse_args()
    try:
        reply = decode(read_bounded(a.capture), a.metrics_id, a.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(1, f"Redfish PSU metrics capture refused: {exc}\n")
    print(json.dumps(reply, sort_keys=True))


if __name__ == "__main__":
    main()
