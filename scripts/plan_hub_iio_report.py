#!/usr/bin/env python3
"""Preview an explicit IIO collection and saved-report handoff without execution."""
import argparse
import json
import re

from check_hub_evidence import check, read_selected_json

CONTRACT = {"schema": 1, "scope": "explicit_bound_linux_iio_device",
            "sample_relation": "separate_reads", "raw_bus_fallback": False}


def plan(capabilities, device, timeout_ms):
    check(type(capabilities.get("capabilities_schema_version")) is int
          and capabilities["capabilities_schema_version"] == 1
          and capabilities.get("os_target") == "linux", "unsupported capabilities")
    contracts = capabilities.get("contracts")
    item = contracts.get("iio_humidity_temperature") if type(contracts) is dict else None
    check(type(item) is dict and item == CONTRACT and
          all(type(item[k]) is type(v) for k,v in CONTRACT.items()), "unsupported IIO report contract")
    check(type(device) is str and re.fullmatch(r"iio:device(0|[1-9][0-9]{0,9})", device)
          and int(device[10:]) <= 2**32 - 1, "invalid selected IIO device")
    check(type(timeout_ms) is int and 1 <= timeout_ms <= 30000, "unsupported IIO timeout")
    return {"plan_schema_version": 1, "kind": "iio-report-preview",
            "argv": ["iio", "humidity-temperature", "--device", device, "--timeout-ms", str(timeout_ms)],
            "execution": "none", "hardware_availability": "not_checked",
            "capture": {"stream": "stdout", "max_bytes": 4096},
            "offline_checker": {"script": "scripts/check_iio_humidity_temperature.py",
                                "device": device, "expected_sha256": "required_after_capture"}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capabilities", required=True)
    p.add_argument("--capabilities-sha256", required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--timeout-ms", type=int, default=5000)
    a = p.parse_args()
    try:
        result = plan(read_selected_json(a.capabilities,a.capabilities_sha256),a.device,a.timeout_ms)
    except (OSError,ValueError,RecursionError) as exc:
        p.exit(1,f"IIO plan rejected: {exc}\n")
    print(json.dumps(result,sort_keys=True))


if __name__ == "__main__":
    main()
