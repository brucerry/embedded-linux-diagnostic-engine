#!/usr/bin/env python3
"""Check a saved SATA link observation without reading a device."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

LIMIT = 4096
FIELDS = ("negotiated", "software_limit", "hardware_limit")
WITHHELD = ("unavailable", "inaccessible", "invalid")


def valid_link(link):
    if type(link) is not str or len(link) > 25 or not re.fullmatch(
            r"link(?:0|[1-9][0-9]{0,9})(?:\.(?:0|[1-9][0-9]{0,9}))?", link):
        return False
    return all(int(part) <= 2**32 - 1 for part in link[4:].split("."))


def verify(raw, link, expected_sha256):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT, "invalid SATA report size")
    check(valid_link(link), "invalid selected SATA link")
    check(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256),
          "expected lowercase SHA-256")
    digest = hashlib.sha256(raw).hexdigest()
    check(digest == expected_sha256, "report differs from selected SHA-256")
    doc = parse(raw)
    base = {"schema_version", "kind", "link", "scope", "status"}
    check(type(doc) is dict and type(doc.get("schema_version")) is int
          and doc["schema_version"] == 1 and doc.get("kind") == "sata_link_speed"
          and doc.get("scope") == "libata_sysfs_attributes_only" and doc.get("link") == link,
          "wrong SATA report scope or link")
    status = doc.get("status")
    observations = {}
    if status == "observed":
        check(doc.keys() == base | set(FIELDS) | {"throughput_measured"}
              and doc["throughput_measured"] is False, "unexpected SATA report fields")
        for key in FIELDS:
            value = doc[key]
            check(type(value) is dict, "invalid SATA speed observation")
            if value.get("status") == "observed":
                check(value.keys() == {"status", "gbps"}
                      and value["gbps"] in ("1.5", "3.0", "6.0"), "invalid SATA speed")
            else:
                check(value.keys() == {"status"} and value["status"] in WITHHELD,
                      "invalid withheld SATA speed")
            observations[key] = value
    else:
        check(doc.keys() == base and status in (*WITHHELD, "changed"), "invalid SATA link state")
    return {"schema_version": 1, "kind": "offline_sata_link_check", "link": link,
            "status": status, "observations": observations, "report_sha256": digest,
            "throughput_measured": False, "drive_health": "not_assessed",
            "hardware_identity": "not_verified"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", required=True)
    cli.add_argument("--link", required=True)
    cli.add_argument("--expected-sha256", required=True)
    args = cli.parse_args()
    try:
        result = verify(read_bounded(args.report), args.link, args.expected_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"SATA link report rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
