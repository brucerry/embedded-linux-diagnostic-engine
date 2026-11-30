#!/usr/bin/env python3
"""Preview a bounded block I/O observation without opening a device."""
import argparse
import json

from check_block_stats_evidence import valid_device
from check_block_window_evidence import LIMIT
from check_hub_evidence import check, read_selected_json

CONTRACT = {
    "schema": 1,
    "minimum_wait_ms": 1,
    "maximum_wait_ms": 2000,
    "identity": "boot_diskseq_sysfs_inode",
}


def plan(capabilities, device, sample_ms):
    check(type(capabilities) is dict
          and type(capabilities.get("capabilities_schema_version")) is int
          and capabilities["capabilities_schema_version"] == 1
          and capabilities.get("os_target") == "linux", "unsupported capabilities")
    contracts = capabilities.get("contracts")
    contract = contracts.get("passive_block_io_window") if type(contracts) is dict else None
    check(type(contract) is dict and contract == CONTRACT
          and all(type(contract[k]) is type(v) for k, v in CONTRACT.items()),
          "unsupported block-window contract")
    check(valid_device(device) and type(sample_ms) is int and 1 <= sample_ms <= 2000,
          "invalid selected block device or sample interval")
    return {
        "plan_schema_version": 1, "kind": "block-window-preview",
        "argv": ["storage", "block-window", "--device", device, "--sample-ms", str(sample_ms)],
        "execution": "none", "hardware_availability": "not_checked",
        "throughput_measured": False,
        "capture": {"stream": "stdout", "max_bytes": LIMIT},
        "offline_checker": {"script": "scripts/check_block_window_evidence.py",
                            "device": device, "sample_ms": sample_ms,
                            "expected_sha256": "required_after_capture"},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capabilities", required=True)
    cli.add_argument("--capabilities-sha256", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--sample-ms", required=True, type=int)
    args = cli.parse_args()
    try:
        result = plan(read_selected_json(args.capabilities, args.capabilities_sha256),
                      args.device, args.sample_ms)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Block-window plan rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
