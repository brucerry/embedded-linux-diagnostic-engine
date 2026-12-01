#!/usr/bin/env python3
"""Check one saved Engine RDMA port report against an explicit selection."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded
from check_rdma_port_capture import FIELDS, CAPTURE_LIMIT, decode

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
STATUSES = {"unavailable", "inaccessible", "invalid"}
SCOPE = {"schema_version": 1, "kind": "passive_rdma_port", "source": "linux_sysfs",
         "rate_scope": "kernel_reported_rdma", "ethernet_line_rate": "not_assessed",
         "hardware_provenance": "not_assessed", "throughput_measured": False,
         "traffic_started": False}


def verify(raw, device, port, expected_sha256=None):
    check(type(device) is str and NAME.fullmatch(device)
          and type(port) is int and 0 <= port <= 2**32 - 1, "invalid expected port selection")
    check(len(raw) <= CAPTURE_LIMIT, "RDMA report exceeds byte limit")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None:
        check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
              "expected a lowercase SHA-256 digest")
        check(digest == expected_sha256, "report differs from expected SHA-256")
    x = parse(raw)
    check(type(x) is dict and x.keys() == SCOPE.keys() | {"selection", "status", "attributes"},
          "invalid RDMA report shape")
    check(all(type(x[k]) is type(v) and x[k] == v for k, v in SCOPE.items()),
          "invalid RDMA report scope")
    sel = x["selection"]
    check(type(sel) is dict and sel.keys() == {"device", "port"} and type(sel["port"]) is int
          and sel == {"device": device, "port": port}, "RDMA report differs from expected selection")
    status = x["status"]
    attributes = x["attributes"]
    check(type(status) is str and type(attributes) is dict, "invalid RDMA status or attributes")
    if status == "observed":
        check(attributes.keys() == FIELDS, "missing observed RDMA attributes")
        for key, v in attributes.items():
            check(type(v) is dict and type(v.get("status")) is str, f"invalid RDMA {key}")
            if v["status"] == "reported":
                text = v.get("raw")
                check(v.keys() == {"status", "raw"} and type(text) is str
                      and 0 < len(text) <= 64 and all(32 <= ord(c) < 127 for c in text)
                      and text == text.strip(), f"invalid RDMA {key} raw value")
            else:
                check(v.keys() == {"status"} and v["status"] in STATUSES,
                      f"invalid withheld RDMA {key}")
    else:
        check(status in STATUSES and not attributes, "invalid withheld RDMA report")
    return {"schema_version": 1, "kind": "passive_rdma_report_check",
            "status": status, "selection": sel, "attributes": attributes,
            "report_sha256": digest,
            "digest_selection": "matched" if expected_sha256 is not None else "unbound",
            "hardware_authenticity": "not_verified", "ethernet_line_rate": "not_assessed",
            "throughput_measured": False}


def compare(report_raw, capture_raw, device, port, expected_report_sha256, expected_capture_sha256):
    """Compare two separately selected saved views, never attribute the capture to a port."""
    check(expected_report_sha256 is not None and expected_capture_sha256 is not None,
          "comparison requires both independently selected SHA-256 digests")
    report = verify(report_raw, device, port, expected_report_sha256)
    capture = decode(capture_raw, expected_capture_sha256)
    comparisons = {}
    for key in sorted(FIELDS):
        r = report["attributes"].get(key, {})
        c = capture["attributes"][key]
        if r.get("status") != "reported" or c["status"] != "reported":
            comparisons[key] = "not_comparable"
        else:
            comparisons[key] = "match" if r["raw"] == c["raw"] else "different"
    states = set(comparisons.values())
    status = ("different" if "different" in states else "not_comparable"
              if "not_comparable" in states else "match")
    return {"schema_version": 1, "kind": "passive_rdma_saved_comparison", "status": status,
            "report_selection": report["selection"], "capture_attribution": "not_present",
            "report_sha256": report["report_sha256"], "capture_sha256": capture["capture_sha256"],
            "attributes": comparisons, "hardware_authenticity": "not_verified",
            "traffic_started": False, "throughput_measured": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--device", required=True)
    cli.add_argument("--port", type=int, required=True)
    cli.add_argument("--expected-sha256")
    cli.add_argument("--capture", help="optional independently saved four-field RDMA capture")
    cli.add_argument("--capture-sha256", help="independently known capture byte digest")
    args = cli.parse_args()
    if args.capture is None and args.capture_sha256 is not None:
        cli.error("--capture-sha256 requires --capture")
    if args.capture is not None and (args.capture_sha256 is None or args.expected_sha256 is None):
        cli.error("--capture requires --expected-sha256 and --capture-sha256")
    try:
        raw = read_bounded(args.report)
        if args.capture is None:
            out = verify(raw, args.device, args.port, args.expected_sha256)
        else:
            out = compare(raw, read_bounded(args.capture), args.device, args.port,
                          args.expected_sha256, args.capture_sha256)
    except (OSError, ValueError, RecursionError) as e:
        cli.exit(1, f"RDMA report refused: {e}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
