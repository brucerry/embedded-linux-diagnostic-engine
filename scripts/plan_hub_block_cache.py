#!/usr/bin/env python3
"""Non-executing reference preview and saved report validator."""
import argparse
import hashlib
import json
import sys
import re
from check_hub_evidence import check, equal, parse, read_bounded

WHOLE_DISK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", re.ASCII)
CONTRACT = {"schema": 1, "scope": "kernel_queue_labels_only", "durability_tested": False}
SCOPE = {"schema_version": 1, "kind": "linux_block_queue_cache",
         "scope": "kernel_queue_labels_only", "sample_relation": "separate_reads",
         "device_opened": False, "state_change": "none", "durability_tested": False}
UNOBSERVED = ("unavailable", "inaccessible", "invalid")


def checked_blob(raw, digest, limit):
    check(type(raw) is bytes and 0 < len(raw) <= limit and type(digest) is str
          and re.fullmatch(r"[a-f0-9]{64}", digest) is not None
          and hashlib.sha256(raw).hexdigest() == digest, "bounded independent digest required")
    return parse(raw)


def describe(capabilities, cap_digest, selection):
    check(type(selection) is dict and selection.keys() == {"diagnostic", "device"}
          and equal(selection["diagnostic"], "block-cache")
          and type(selection["device"]) is str
          and WHOLE_DISK.fullmatch(selection["device"]) is not None,
          "select a single explicit whole disk name")
    cap = checked_blob(capabilities, cap_digest, 131072)
    check(equal(cap.get("capabilities_schema_version"), 1) and equal(cap.get("os_target"), "linux")
          and type(cap.get("contracts")) is dict
          and equal(cap["contracts"].get("passive_block_queue_cache"), CONTRACT),
          "requires exact Linux cache-label capability")
    return {"id": "block-cache", "argvPreview": ["storage", "block-cache", "--device", selection["device"]],
            "canExecute": False, "hostSampled": False, "changesSettings": False,
            "deviceOpened": False, "durabilityTested": False,
            "capabilitiesSHA256": cap_digest, "requiresUserRunSelection": True}


def verify_report(capabilities, cap_digest, raw, digest, selection):
    out = describe(capabilities, cap_digest, selection)
    data = checked_blob(raw, digest, 4096)
    check(data.keys() == SCOPE.keys() | {"device", "result"}
          and all(equal(data[k], v) for k, v in SCOPE.items())
          and equal(data["device"], selection["device"]), "report context or device differs")
    result = data["result"]
    check(type(result) is dict, "result must be an object")
    if result.get("status") == "observed":
        check(result.keys() == {"status", "write_cache", "fua"}, "observed rows missing or extra")
        for k in ("write_cache", "fua"):
            row = result[k]
            check(type(row) is dict, "invalid cache row")
            if row.get("status") == "observed":
                check(row.keys() == {"status", "value"}, "invalid observed row keys")
                v = row["value"]
                check((k == "fua" and type(v) is bool) or
                      (k == "write_cache" and type(v) is str and v in ("write_back", "write_through")),
                      "invalid cache observation value")
            else:
                check(row.keys() == {"status"} and row["status"] in UNOBSERVED,
                      "unobserved row cannot declare a value")
    else:
        check(result.keys() == {"status"} and result["status"] in (*UNOBSERVED, "changed"),
              "invalid withheld device result")
    return out | {"reportSHA256": digest, "device": selection["device"], "evidence": result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", required=True, help="selected whole-disk name")
    parser.add_argument("--capabilities", required=True, help="saved Engine capabilities JSON")
    parser.add_argument("--capabilities-sha256", required=True)
    parser.add_argument("--report", help="saved block-cache JSON; omit for a preview")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        check((args.report is None) == (args.report_sha256 is None),
              "report path and independent SHA-256 must be provided together")
        cap = read_bounded(args.capabilities, max_bytes=131072)
        selector = {"diagnostic": "block-cache", "device": args.device}
        if args.report is None:
            result = describe(cap, args.capabilities_sha256, selector)
        else:
            raw = read_bounded(args.report, max_bytes=4096)
            result = verify_report(cap, args.capabilities_sha256, raw, args.report_sha256, selector)
    except (OSError, ValueError, RecursionError):
        print("Block-cache handoff refused: invalid selector, saved bytes, digest or schema.",
              file=sys.stderr)
        return 1
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
