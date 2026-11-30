"""Compare two selected offline Linux block-stat reports; never sample a device."""
import argparse
import hashlib
import json
import re

from check_block_stats_evidence import FIELDS, valid_device, verify
from check_hub_evidence import check, parse, read_bounded

HEX = r"[a-f0-9]{64}"
UUID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"


def receipt(blob, pin, report, device):
    check(type(blob) is bytes and 0 < len(blob) <= 4096 and type(pin) is str
          and re.fullmatch(HEX, pin) and hashlib.sha256(blob).hexdigest() == pin,
          "capture receipt differs from selected SHA-256")
    row = parse(blob)
    check(type(row) is dict and row.keys() == {
        "schema", "device", "target", "boot_id", "attachment", "boottime_ns", "report_sha256"
    } and type(row["schema"]) is int and row["schema"] == 1
          and row["device"] == device and row["report_sha256"] == report,
          "capture receipt does not bind the selected report")
    for key, regex in (("target", HEX), ("boot_id", UUID), ("attachment", HEX),
                       ("boottime_ns", r"[1-9][0-9]{0,19}")):
        check(type(row[key]) is str and re.fullmatch(regex, row[key]), "invalid capture receipt field")
    check(int(row["boottime_ns"]) < 2**64, "unsupported capture time")
    return row


def compare(before, after, device):
    # Each tuple is (saved report bytes, selected report SHA, external receipt bytes, selected receipt SHA).
    check(valid_device(device), "invalid selected block device")
    a, b = [verify(item[0], device, item[1]) for item in (before, after)]
    check(a["status"] == b["status"] == "observed", "two observed snapshots required")
    first, second = [receipt(item[2], item[3], item[1], device) for item in (before, after)]
    check(all(first[k] == second[k] for k in ("target", "boot_id", "attachment")),
          "capture receipts differ in target, boot, or attachment")
    check(int(first["boottime_ns"]) < int(second["boottime_ns"]), "capture time must increase")
    result = {}
    for k in FIELDS:
        x, y = a["counters"].get(k), b["counters"].get(k)
        if x is None or y is None:
            if x is not None or y is not None:
                result[k] = {"status": "not_comparable", "reason": "field_missing"}
            continue
        if k == "in_flight":
            result[k] = {"status": "gauge", "before": x, "after": y}
        elif int(y) < int(x):
            result[k] = {"status": "decreased_or_reset"}
        else:
            result[k] = {"status": "observed", "delta": str(int(y)-int(x))}
    return {"schema": 1, "kind": "offline_block_io_counter_comparison", "device": device,
            "identity": "caller_receipts_matched_not_authenticated", "throughput_measured": False,
            "counters": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--device", required=True)
    for label in ("before", "after"):
        cli.add_argument("--" + label, nargs=4, required=True, metavar=(
            "REPORT", "REPORT_SHA256", "CAPTURE_RECEIPT", "RECEIPT_SHA256"))
    args = cli.parse_args()
    try:
        inputs = [(read_bounded(report, max_bytes=4096), report_sha,
                   read_bounded(capture, max_bytes=4096), receipt_sha)
                  for report, report_sha, capture, receipt_sha in (args.before, args.after)]
        result = compare(*inputs, args.device)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Block comparison rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
