#!/usr/bin/env python3
"""Verify a saved selected HDMI connector observation without touching hardware."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

NAME = re.compile(r"card[0-9]+-HDMI-[AB]-[0-9]+", re.ASCII)


def verify(raw, connector, digest):
    check(type(connector) is str and len(connector) <= 32 and NAME.fullmatch(connector),
          "invalid selected HDMI connector")
    check(type(raw) is bytes and 0 < len(raw) <= 8192, "invalid HDMI observation size")
    sha = hashlib.sha256(raw).hexdigest()
    check(type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest) and digest == sha,
          "HDMI observation differs from expected SHA-256")
    q = parse(raw)
    fields = {"schema_version", "kind", "connector", "scope", "status"}
    check(type(q) is dict and type(q.get("schema_version")) is int and
          q["schema_version"] == 1 and q.get("kind") == "hdmi_connector_observation" and
          q.get("scope") == "selected_drm_attributes_only", "unsupported HDMI contract")
    check(q.get("connector") == connector, "observation differs from selected HDMI connector")
    status = q.get("status")
    if status == "observed":
        fields |= {"connection", "encoder", "advertised_modes", "active_timing"}
        modes = q.get("advertised_modes")
        check(q.get("connection") in ("connected", "disconnected", "unknown") and
              q.get("encoder") in ("enabled", "disabled") and q.get("active_timing") == "not_assessed"
              and type(modes) is list and len(modes) <= 64 and all(
                  type(name) is str and 1 <= len(name) <= 32 and
                  all(32 <= ord(c) < 127 for c in name) for name in modes),
              "invalid HDMI observed fields")
    else:
        check(status in ("unavailable", "inaccessible", "invalid", "changed"), "invalid HDMI status")
    check(q.keys() == fields, "unexpected HDMI observation fields")
    return {"kind": "offline_hdmi_connector_check", "schema_version": 1,
            "connector": connector, "report_sha256": sha, "status": status,
            "observation": {k: q[k] for k in ("connection", "encoder", "advertised_modes")}
            if status == "observed" else None, "hardware_identity": "not_verified",
            "active_timing": "not_assessed", "device_sampled": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("report", "connector", "expected-sha256"):
        p.add_argument("--" + option, required=True)
    a = p.parse_args()
    try:
        result = verify(read_bounded(a.report), a.connector, a.expected_sha256)
    except (OSError, ValueError, RecursionError) as e:
        p.exit(1, f"HDMI report rejected: {e}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
