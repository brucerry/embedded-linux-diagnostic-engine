#!/usr/bin/env python3
"""Compare two independently selected saved Redfish Sensor captures offline."""
import argparse
from decimal import Decimal, localcontext
import json

from check_hub_evidence import check, read_bounded
from check_redfish_electrical_capture import KINDS, decode
from check_redfish_system_capture import CAP


def compare(before, after, *, before_sha256, after_sha256, sensor_id, quantity):
    check(before_sha256 is not None and after_sha256 is not None, "selected digests required")
    a = decode(before, sensor_id, quantity, before_sha256)
    b = decode(after, sensor_id, quantity, after_sha256)
    old, new = a["reading"], b["reading"]
    result = {"status": "not_comparable", "reason": "one_or_more_readings_not_reported"}
    if old["status"] == new["status"] == "reported":
        value_key = KINDS[quantity][2]
        with localcontext() as context:
            context.prec = 40
            delta = Decimal(new[value_key]) - Decimal(old[value_key])
        result = {"status": "compared", "delta": {
            "value": format(delta, "f"), "unit": KINDS[quantity][1][0],
        }}
    return {"schema_version": 1, "kind": "redfish_saved_electrical_comparison",
            "sensor_id": sensor_id, "quantity": quantity, "result": result,
            "before": {"capture_sha256": a["capture_sha256"], "reading": old},
            "after": {"capture_sha256": b["capture_sha256"], "reading": new},
            "same_physical_sensor": "not_verified", "capture_order": "caller_selected_not_verified",
            "electrical_health": "not_assessed", "live_request": "not_performed",
            "actions_performed": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", required=True)
    cli.add_argument("--after", required=True)
    cli.add_argument("--before-sha256", required=True)
    cli.add_argument("--after-sha256", required=True)
    cli.add_argument("--sensor-id", required=True)
    cli.add_argument("--quantity", required=True, choices=KINDS)
    args = cli.parse_args()
    try:
        out = compare(read_bounded(args.before, max_bytes=CAP),
                      read_bounded(args.after, max_bytes=CAP),
                      before_sha256=args.before_sha256, after_sha256=args.after_sha256,
                      sensor_id=args.sensor_id, quantity=args.quantity)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Redfish electrical comparison refused: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
