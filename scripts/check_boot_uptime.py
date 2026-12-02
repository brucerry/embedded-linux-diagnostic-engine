#!/usr/bin/env python3
"""Inspect a saved procfs uptime report, without inferring reboot or host identity."""
import argparse
import hashlib
import hmac
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
BASE = {"schema_version": 1, "kind": "boot_uptime", "scope": "procfs_uptime",
        "unit": "centiseconds"}


def verify(raw, pin=None):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid boot uptime capture size")
    sha = hashlib.sha256(raw).hexdigest()
    if pin is not None:
        check(type(pin) is str and re.fullmatch(r"[a-f0-9]{64}", pin), "invalid selected SHA-256")
        check(hmac.compare_digest(pin, sha), "boot uptime capture differs from selected SHA-256")
    obj = parse(raw)
    check(obj.keys() == BASE.keys() | {"elapsed"} and type(obj["schema_version"]) is int
          and all(obj[key] == wanted for key, wanted in BASE.items()), "invalid boot uptime contract")
    elapsed = obj["elapsed"]
    check(type(elapsed) is dict and type(elapsed.get("status")) is str, "invalid elapsed reading")
    if elapsed["status"] == "observed":
        value = elapsed.get("value")
        check(elapsed.keys() == {"status", "value"} and type(value) is str
              and re.fullmatch(r"0|[1-9][0-9]{0,19}", value)
              and int(value) <= (1 << 64) - 1, "invalid elapsed centiseconds")
    else:
        check(elapsed.keys() == {"status"} and elapsed["status"] in ("unavailable", "inaccessible", "invalid"),
              "invalid withheld elapsed reading")
    return {"schema_version": 1, "kind": "offline_boot_uptime_check", "elapsed": elapsed,
            "unit": BASE["unit"], "report_sha256": sha,
            "digest_selection": "matched" if pin else "unbound",
            "boot_continuity": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256")
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Boot uptime report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
