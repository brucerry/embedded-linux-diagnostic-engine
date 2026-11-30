#!/usr/bin/env python3
"""Compare two separately selected, saved Engine tegrastats decodes offline."""
import argparse
import json

from check_hub_evidence import read_bounded
from check_tegrastats_evidence import verify


def compare(before, after, *, before_sha256, after_sha256, rail=None):
    if before_sha256 is None or after_sha256 is None:
        raise ValueError("both selected report digests are required")
    a = verify(before, rail, before_sha256)
    b = verify(after, rail, after_sha256)
    deltas = {}
    for label, old in a["metrics"].items():
        new = b["metrics"][label]
        if old["status"] != "observed" or new["status"] != "observed":
            row = {"status": "not_comparable", "reason": "observation_unavailable"}
        elif label == "gpu_frequency_mhz":
            # tegrastats reports an ordered list without stable engine identities.
            row = {"status": "not_comparable", "reason": "engine_identity_unverified"}
        else:
            row = {"status": "compared", "delta": new["value"] - old["value"]}
        deltas[label] = {"before": old, "after": new, **row}

    selected_rail = None
    if rail is not None:
        old = a["selected_rail"]["observation"]
        new = b["selected_rail"]["observation"]
        row = {"status": "not_comparable", "reason": "observation_unavailable"}
        if old["status"] == new["status"] == "observed":
            row = {"status": "compared", "delta_mw": {
                key: new["value"][key] - old["value"][key] for key in ("instant_mw", "average_mw")
            }}
        selected_rail = {"label": rail, "before": old, "after": new, **row}

    return {"schema_version": 1, "kind": "offline_tegrastats_comparison",
            "before_sha256": a["report_sha256"], "after_sha256": b["report_sha256"],
            "metrics": deltas, "selected_rail": selected_rail, "device_sampled": False,
            "capture_identity": "not_verified", "same_device": "not_established",
            "capture_order": "caller_selected_not_verified", "gpu_power_scope": "not_inferred"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--before", required=True)
    cli.add_argument("--after", required=True)
    cli.add_argument("--before-sha256", required=True)
    cli.add_argument("--after-sha256", required=True)
    cli.add_argument("--rail")
    args = cli.parse_args()
    try:
        out = compare(read_bounded(args.before, max_bytes=8192),
                      read_bounded(args.after, max_bytes=8192),
                      before_sha256=args.before_sha256, after_sha256=args.after_sha256,
                      rail=args.rail)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Jetson comparison rejected: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
