#!/usr/bin/env python3
"""Verify a saved CPU cache observation without sampling hardware."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 128 * 1024
WITHHELD = ("unavailable", "inaccessible", "invalid")
NUMERIC = ("level", "capacity_bytes", "line_bytes")


def verify(raw, cpu, index, expected_sha256):
    check(type(cpu) is int and 0 <= cpu <= 9999999 and type(index) is int and 0 <= index <= 4095,
          "invalid selected CPU or cache index")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "expected bounded CPU cache report")
    check(type(expected_sha256) is str and re.fullmatch(r"[a-f0-9]{64}", expected_sha256),
          "expected independently selected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from expected SHA-256")
    row = parse(raw)
    check(row.keys() == {"schema_version", "kind", "scope", "cpu", "cache_index", "sample_relation",
                         "performance", "state_change", "result"}, "invalid CPU cache fields")
    check(type(row["schema_version"]) is int and row["schema_version"] == 1
          and type(row["cpu"]) is int and row["cpu"] == cpu
          and type(row["cache_index"]) is int and row["cache_index"] == index
          and row["kind"] == "linux_cpu_cache" and row["scope"] == "kernel_cache_labels_only"
          and row["sample_relation"] == "separate_reads" and row["performance"] == "not_assessed"
          and row["state_change"] == "none", "unsupported or differently selected CPU cache report")
    result = row["result"]
    check(type(result) is dict, "invalid cache result")
    if result.get("status") == "observed":
        check(result.keys() == set(NUMERIC) | {"status", "cache_type", "shared_cpus"}, "invalid cache fields")
        for key in (*NUMERIC, "cache_type", "shared_cpus"):
            field = result[key]
            check(type(field) is dict, "invalid cache field")
            if field.get("status") != "observed":
                check(field.keys() == {"status"} and field["status"] in WITHHELD, "invalid withheld cache field")
            elif key == "shared_cpus":
                cpus = field.get("cpus")
                check(field.keys() == {"status", "cpus"} and type(cpus) is list and len(cpus) <= 8192
                      and all(type(n) is int and 0 <= n <= 0xffffffff for n in cpus)
                      and all(a < b for a, b in zip(cpus, cpus[1:])), "invalid sharing list")
            else:
                v = field.get("value")
                check(field.keys() == {"status", "value"} and type(v) is str, "invalid cache value")
                if key == "cache_type":
                    check(v in ("Data", "Instruction", "Unified", "Separate"), "invalid cache type")
                else:
                    check(re.fullmatch(r"0|[1-9][0-9]{0,19}", v) and int(v) <= 0xffffffffffffffff,
                          "invalid unsigned cache value")
                    if key == "capacity_bytes":
                        check(int(v) % 1024 == 0, "invalid capacity conversion")
    else:
        check(result.keys() == {"status"} and result["status"] in WITHHELD + ("changed",),
              "invalid withheld cache result")
    return {"schema_version": 1, "kind": "offline_cpu_cache_check", "cpu": cpu, "cache_index": index,
            "report_sha256": digest, "result": result, "scope": row["scope"],
            "sample_relation": row["sample_relation"], "performance": "not_assessed",
            "state_change": "none", "host_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--cpu", type=int, required=True)
    cli.add_argument("--index", type=int, required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(verify(read_bounded(args.report, max_bytes=LIMIT), args.cpu, args.index,
                                args.expected_sha256), sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"CPU cache report rejected: {exc}\n")


if __name__ == "__main__":
    main()
