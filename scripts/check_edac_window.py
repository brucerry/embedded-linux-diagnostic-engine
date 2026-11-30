#!/usr/bin/env python3
"""Check one saved EDAC counter window offline without authenticating hardware."""
import argparse
import hashlib
import json

from check_hub_evidence import EDAC_CONTROLLER, check, parse, read_bounded, verify_edac_reading

LIMIT = 4096
NO_COMPARE = {"status": "observation_state_changed"}


def same_file_reported_delta(a, b):
    if a["status"] == b["status"]:
        if a["status"] != "observed":
            return a
        return {"status": "observed", "value": str(int(b["value"]) - int(a["value"]))}
    return NO_COMPARE


def verify(raw, controller, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid EDAC window size")
    check(type(controller) is str and EDAC_CONTROLLER.fullmatch(controller), "invalid selected controller")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256, "report differs from expected SHA-256")
    report = parse(raw)
    check(report.keys() == {"schema_version", "kind", "controller", "source", "result"}
          and type(report["schema_version"]) is int and report["schema_version"] == 1
          and report["kind"] == "linux_edac_memory" and report["source"] == "linux_sysfs"
          and report["controller"] == controller, "invalid EDAC window selection")
    w = report["result"]
    check(type(w) is dict and w.keys() == {"requested_wait_ms", "observation_window_ms", "before", "after", "delta"},
          "invalid EDAC window fields")
    ms, elapsed = w["requested_wait_ms"], w["observation_window_ms"]
    check(type(ms) is int and type(elapsed) is int and 1 <= ms <= 2000 and ms <= elapsed < 2**128,
          "invalid EDAC window interval")
    a, b = w["before"], w["after"]
    verify_edac_reading(a)
    verify_edac_reading(b)
    delta = w["delta"]
    check(type(delta) is dict, "invalid EDAC delta")
    if a["status"] != "observed" or b["status"] != "observed":
        reason, counts = "controller_observation_unavailable", None
    else:
        ages = a["seconds_since_reset"], b["seconds_since_reset"]
        keys = ("ce_count", "ue_count")
        if any(item["status"] != "observed" for item in ages):
            reason, counts = "reset_age_unavailable", None
        elif int(ages[1]["value"]) < int(ages[0]["value"]):
            reason, counts = "reset_age_decreased", None
        elif int(ages[1]["value"]) <= elapsed // 1000 + 1:
            reason, counts = "reset_continuity_indeterminate", None
        else:
            counts = {k: same_file_reported_delta(a["counters"][k], b["counters"][k]) for k in keys}
            if any(int(x.get("value", "0")) < 0 for x in counts.values()):
                reason, counts = "counter_decreased", None
            else:
                reason = None
        # Controller identity comparison takes precedence. Its raw device/inode is not in the report.
        if delta == {"status": "not_comparable", "reason": "controller_changed"}:
            reason, counts = "controller_changed", None
    expected = ({"status": "not_comparable", "reason": reason} if reason else
                {"status": "compared", "counters": counts})
    check(delta == expected, "EDAC delta disagrees with its snapshots")
    return {"schema_version": 1, "kind": "offline_edac_window_check", "controller": controller,
            "report_sha256": digest, "result": w, "controller_continuity": "not_verified",
            "hardware_authenticity": "not_verified", "memory_health": "not_assessed"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--controller", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.controller, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"EDAC window rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
