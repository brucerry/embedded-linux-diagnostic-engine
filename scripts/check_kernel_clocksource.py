#!/usr/bin/env python3
"""Validate saved Linux clocksource label evidence, without re-sampling the kernel."""
import argparse
import hashlib
import hmac
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 8192
BASE = {"schema_version": 1, "kind": "kernel_clocksource", "scope": "clocksource0_sysfs",
        "sample_relation": "separate_reads"}
FIELDS = {"active_label_comparison", "active_before", "active_after", "listed_sources"}


def label(value):
    return type(value) is str and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", value) is not None


def reading(value, list_mode=False):
    check(type(value) is dict and type(value.get("status")) is str, "invalid clocksource reading")
    if value["status"] == "observed":
        key = "values" if list_mode else "value"
        check(value.keys() == {"status", key}, "unexpected clocksource reading fields")
        data = value[key]
        if list_mode:
            check(type(data) is list and 1 <= len(data) <= 64 and all(label(x) for x in data)
                  and len(set(data)) == len(data), "invalid or duplicate listed clocksource")
        else:
            check(label(data), "invalid active clocksource label")
        return data
    check(value.keys() == {"status"} and value["status"] in ("unavailable", "inaccessible", "invalid"),
          "invalid withheld clocksource reading")
    return None


def verify(raw, pin=None):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid clocksource capture size")
    sha = hashlib.sha256(raw).hexdigest()
    if pin is not None:
        check(type(pin) is str and re.fullmatch(r"[a-f0-9]{64}", pin), "invalid selected SHA-256")
        check(hmac.compare_digest(pin, sha), "clocksource capture differs from selected SHA-256")
    obj = parse(raw)
    check(obj.keys() == BASE.keys() | FIELDS and type(obj["schema_version"]) is int
          and all(obj[k] == v for k, v in BASE.items()), "invalid clocksource contract")
    pre = reading(obj["active_before"])
    post = reading(obj["active_after"])
    reading(obj["listed_sources"], list_mode=True)
    comparison = "not_assessed" if None in (pre, post) else "same_label" if pre == post else "different_labels"
    check(obj["active_label_comparison"] == comparison, "clocksource comparison mismatches the saved readings")
    return {"schema_version": 1, "kind": "offline_kernel_clocksource_check",
            "active_label_comparison": comparison, "report_sha256": sha,
            "digest_selection": "matched" if pin else "unbound",
            "continuity": "not_assessed", "accuracy": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256")
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Clocksource report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
