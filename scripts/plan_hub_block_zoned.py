#!/usr/bin/env python3
"""Validate saved zoned-storage evidence without opening devices or running commands."""
import argparse
import hashlib
import json
import sys
import re
from check_hub_evidence import check, equal, parse, read_bounded

DISK = re.compile("[A-Za-z0-9][A-Za-z0-9_-]{0,31}", re.ASCII)
DECIMAL = re.compile("0|[1-9][0-9]{0,19}", re.ASCII)
CONTRACT = {"schema": 1, "scope": "kernel_queue_labels_only",
            "count_encoding": "decimal_string", "zone_command_issued": False}
SCOPE = {"schema_version": 1,"kind":"linux_block_zoned",
         "scope":"kernel_queue_labels_only","sample_relation":"separate_reads",
         "device_opened":False,"zone_command_issued":False,"state_change":"none"}
NOT_OBSERVED = ("unavailable","inaccessible","invalid")
FIELDS = {"model", "nr_zones", "max_open_zones", "max_active_zones"}
ZONED_MODELS = ("host_aware", "host_managed")


def independent(raw, digest, limit):
    check(type(raw) is bytes and 0 < len(raw) <= limit and type(digest) is str and
          re.fullmatch("[0-9a-f]{64}",digest) is not None and
          hashlib.sha256(raw).hexdigest()==digest, "bounded digest mismatch")
    return parse(raw)


def preview(caps, cap_sha, selected):
    check(type(selected) is dict and selected.keys()=={"id","device"} and
          selected["id"]=="block-zoned" and type(selected["device"]) is str and
          DISK.fullmatch(selected["device"]) is not None, "invalid explicit whole-disk choice")
    cap = independent(caps,cap_sha,131072)
    check(equal(cap.get("capabilities_schema_version"),1) and equal(cap.get("os_target"),"linux")
          and type(cap.get("contracts")) is dict and
          equal(cap["contracts"].get("passive_block_zoned"),CONTRACT), "missing read-only capability")
    return {"argvPreview":["storage","block-zoned","--device",selected["device"]],
            "device":selected["device"],"canExecute":False,"requiresUserRunSelection":True,
            "hostSampled":False,"zoneCommandIssued":False,"changesSettings":False,"capabilitiesSHA256":cap_sha}


def verify(caps, cap_sha, selected, raw, sha):
    plan = preview(caps,cap_sha,selected)
    data = independent(raw,sha,4096)
    check(data.keys()==SCOPE.keys()|{"device","result"} and equal(data["device"],selected["device"]) and
          all(equal(data[k], v) for k,v in SCOPE.items()), "report envelope or device differs")
    result = data["result"]
    check(type(result) is dict and "status" in result, "missing status")
    if result["status"]=="observed":
        check(result.keys() == FIELDS|{"status"}, "result inventory differs")
        for field in sorted(FIELDS):
            value = result[field]
            check(type(value) is dict and "status" in value, "invalid observation")
            if value["status"]=="observed":
                n = value.get("value")
                check(value.keys() == {"status", "value"} and type(n) is str,
                      "observation requires an explicit text value")
                if field == "model":
                    check(n in ("none", *ZONED_MODELS), "unknown zone model")
                else:
                    check(DECIMAL.fullmatch(n) is not None and int(n) <= 2**64 - 1,
                          "not an exact u64 count")
            else:
                check(value.keys()=={"status"} and value["status"] in NOT_OBSERVED, "withheld value is not observed")
    else:
        check(result.keys()=={"status"} and result["status"] in (*NOT_OBSERVED,"changed"),"invalid device result")
    limits = {}
    if result["status"] == "observed":
        model = result["model"].get("value")
        for kind in ("max_open_zones", "max_active_zones"):
            obs = result[kind]
            if obs["status"] != "observed":
                meaning = "not_observed"
            elif model == "none":
                meaning = "not_applicable"
            elif model not in ZONED_MODELS:
                meaning = "unknown_model"
            else:
                meaning = "no_limit_reported" if obs["value"] == "0" else "limit_reported"
            limits[kind] = meaning
    return plan | {"evidence": result, "limitInterpretation": limits, "reportSHA256": sha}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", required=True, help="selected whole-disk name")
    parser.add_argument("--capabilities", required=True, help="saved Engine capabilities JSON")
    parser.add_argument("--capabilities-sha256", required=True)
    parser.add_argument("--report", help="saved zoned-storage JSON; omit for a preview")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        check((args.report is None) == (args.report_sha256 is None),
              "report path and independent SHA-256 must be provided together")
        cap = read_bounded(args.capabilities, max_bytes=131072)
        selector = {"id": "block-zoned", "device": args.device}
        if args.report is None:
            result = preview(cap, args.capabilities_sha256, selector)
        else:
            raw = read_bounded(args.report, max_bytes=4096)
            result = verify(cap, args.capabilities_sha256, selector, raw, args.report_sha256)
    except (OSError, ValueError, RecursionError):
        print("Zoned-storage handoff refused: invalid selector, saved bytes, digest or schema.",
              file=sys.stderr)
        return 1
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
