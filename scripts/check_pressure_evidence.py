#!/usr/bin/env python3
"""Check a saved Engine Linux pressure snapshot or series without sampling a device."""
import argparse
import hashlib
import json

from check_hub_evidence import (
    check, parse, read_bounded, verify_pressure_series, verify_pressure_snapshot,
)

LIMIT = 65536


def verify(raw, expected_sha256, *, evidence, expected_samples=None, expected_gap_ms=None):
    check(evidence in ("snapshot", "series"), "invalid pressure evidence type")
    if evidence == "snapshot":
        check(expected_samples is None and expected_gap_ms is None,
              "snapshot cannot have a series plan")
    else:
        check(type(expected_samples) is int and 2 <= expected_samples <= 8
              and type(expected_gap_ms) is int and 100 <= expected_gap_ms <= 1000,
              "series requires a bounded sample count and gap")
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid pressure report size")
    digest = hashlib.sha256(raw).hexdigest()
    check(type(expected_sha256) is str and digest == expected_sha256,
          "report differs from selected SHA-256")
    report = parse(raw)
    if evidence == "snapshot":
        verify_pressure_snapshot(report)
        snapshots = [report]
    else:
        # Standalone output has no enclosing command elapsed time. Validate only the
        # recorded monotonic structure and the expected request, not data provenance.
        verify_pressure_series(report, (1 << 128) - 1)
        check(report["sample_count"] == expected_samples
              and report["requested_gap_ms"] == expected_gap_ms,
              "pressure series differs from expected plan")
        snapshots = [row["pressure"] for row in report["samples"]]
    states = {key: [item[key]["status"] for item in snapshots]
              for key in ("cpu", "memory", "io")}
    return {"schema_version": 1, "kind": "offline_pressure_check", "evidence": evidence,
            "report_sha256": digest, "sample_count": len(snapshots), "resource_status": states,
            "origin": "not_verified", "rate": "not_assessed", "device_sampled": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--expected-sha256", required=True)
    cli.add_argument("--evidence", choices=("snapshot", "series"), required=True)
    cli.add_argument("--expected-samples", type=int)
    cli.add_argument("--expected-gap-ms", type=int)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report, max_bytes=LIMIT), args.expected_sha256,
                        evidence=args.evidence, expected_samples=args.expected_samples,
                        expected_gap_ms=args.expected_gap_ms)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Pressure evidence rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
