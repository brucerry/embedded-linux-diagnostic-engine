#!/usr/bin/env python3
"""Verify saved queue policy labels; never query sysfs or tune a disk."""
import argparse
import json
import sys
from check_hub_evidence import check, equal, read_bounded
from plan_hub_block_scheduler import independent
from plan_hub_block_transfer_limits import DECIMAL, DISK, UNOBSERVED

SCOPE = "kernel_queue_policy_labels_only"
CONTRACT = {"schema": 1, "scope": SCOPE, "state_change": "none"}
REPORT = {"schema_version": 1, "kind": "linux_block_queue_policy", "scope": SCOPE,
          "sample_relation": "separate_reads", "device_opened": False, "state_change": "none"}
POLICIES = ("none", "submitting_cpu_group", "submitting_cpu")
FIELDS = {"read_ahead": "bytes", "request_allocation_limit": "count", "completion_affinity": "policy"}


def verify(caps, cap_sha, disk, raw, sha):
    check(type(disk) is str and DISK.fullmatch(disk) is not None, "invalid whole disk")
    cap = independent(caps, cap_sha, 131072)
    check(equal(cap.get("capabilities_schema_version"), 1)
          and equal(cap.get("os_target"), "linux") and type(cap.get("contracts")) is dict
          and equal(cap["contracts"].get("passive_block_queue_policy"), CONTRACT),
          "saved capabilities do not declare the read-only policy contract")
    data = independent(raw, sha, 4096)
    check(data.keys()==REPORT.keys() | {"device", "result"} and equal(data["device"], disk)
          and all(equal(data[k], v) for k,v in REPORT.items()), "saved report scope or disk differs")
    result = data["result"]
    check(type(result) is dict and "status" in result, "missing result status")
    if result["status"] != "observed":
        check(result.keys()=={"status"} and result["status"] in (*UNOBSERVED, "changed"),
              "unobserved report must not include policy labels")
    else:
        check(result.keys()==FIELDS.keys() | {"status"}, "wrong saved queue policy fields")
        for key, unit in FIELDS.items():
            row=result[key]
            check(type(row) is dict and "status" in row, "missing label status")
            if row["status"] != "observed":
                check(row.keys()=={"status"} and row["status"] in UNOBSERVED,
                      "unobserved label must not have a value")
                continue
            val=row.get("value")
            check(row.keys()=={"status", "unit", "value"} and row["unit"]==unit
                  and type(val) is str, "invalid saved unit or value")
            if unit=="policy":
                check(val in POLICIES, "unknown affinity policy")
            else:
                check(DECIMAL.fullmatch(val) and int(val)<=2**64-1
                      and (unit!="bytes" or int(val)%1024==0), "invalid numeric policy label")
    return {"device":disk,"canExecute":False,"hostSampled":False,"changesSettings":False,
            "capabilitiesSHA256":cap_sha,"reportSHA256":sha,"evidence":result}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for arg in ("device","capabilities","capabilities-sha256","report","report-sha256"):
        parser.add_argument("--"+arg,required=True)
    args=parser.parse_args(argv)
    try:
        result=verify(read_bounded(args.capabilities,max_bytes=131072),args.capabilities_sha256,
                      args.device,read_bounded(args.report,max_bytes=4096),args.report_sha256)
    except (ValueError,OSError,RecursionError):
        print("Queue policy handoff refused: invalid saved bytes, digest, disk or schema.",file=sys.stderr)
        return 1
    print(json.dumps(result,separators=(",",":")))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
