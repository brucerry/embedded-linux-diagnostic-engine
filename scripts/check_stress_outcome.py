#!/usr/bin/env python3
"""Check the final status in a saved Engine stress summary and event stream."""
import argparse
import hashlib
import json
import re

from check_hub_evidence import check, parse, read_bounded

MAX_STREAM = 1024 * 1024
MAX_ROWS = 4034
OUTCOMES = {
    "completed": {"duration_limit", "round_target", "storage_budget"},
    "cancelled": {"stdin_closed"},
    "failed": {"execution_error"},
}
EVENT_FIELDS = {"event_schema_version", "sequence", "event", "elapsed_monotonic_ms",
                "rounds_completed"}
STATUS_FIELDS = ("status", "stop_reason", "rounds_completed")
UNITS = {"cpu": "iterations", "ram": "bytes_copied",
         "network": "loopback_bytes_received", "storage": "bytes_verified"}


def number(x):
    return type(x) is int and 0 <= x < 1 << 64


def selected(raw, expected, limit):
    check(type(raw) is bytes and 0 < len(raw) <= limit, "invalid stress evidence size")
    check(type(expected) is str and re.fullmatch(r"[0-9a-f]{64}", expected),
          "expected lowercase SHA-256")
    check(hashlib.sha256(raw).hexdigest() == expected, "stress evidence differs from selected bytes")


def verify(summary, events, summary_digest, events_digest, exit_code, run_id=None, *,
           expected_duration_secs=None, expected_workloads=None):
    selected(summary, summary_digest, 16384)
    selected(events, events_digest, MAX_STREAM)
    check(type(exit_code) is int and 0 <= exit_code <= 125, "select a normal process exit code")
    s = parse(summary)
    check(type(s.get("summary_schema_version")) is int and s["summary_schema_version"] == 1
          and s.get("kind") == "stress_auto", "unsupported stress summary")
    if run_id is None:
        check("run_id" not in s, "stress evidence has a run ID; select it separately")
        run_keys = set()
    else:
        check(type(run_id) is str and re.fullmatch(r"[a-f0-9]{32}", run_id) and run_id != "0" * 32,
              "invalid selected stress run ID")
        check(s.get("run_id") == run_id, "stress summary belongs to a different run")
        run_keys = {"run_id"}
    status, reason = s.get("status"), s.get("stop_reason")
    check(type(status) is str and status in OUTCOMES and type(reason) is str
          and reason in OUTCOMES[status], "invalid reported outcome")
    check((exit_code == 0) == (status == "completed"), "process exit disagrees with outcome")
    rounds, target, partial = (s.get(k) for k in
                              ("rounds_completed", "target_rounds", "final_partial_rounds"))
    check("target_rounds" in s and number(rounds) and number(partial) and partial <= 1
          and (target is None or type(target) is int and 1 <= target <= 5 and rounds <= target),
          "invalid stress round counts")
    if target is not None:
        check(partial == 0 and ((rounds == target) == (reason == "round_target")),
              "fixed rounds disagree with outcome")
        check(reason not in ("duration_limit", "storage_budget"), "timed outcome on fixed rounds")
    else:
        check(reason != "round_target", "missing finite round target")
    check(events.endswith(b"\n"), "stress stream has an incomplete last line")
    lines = events.split(b"\n")[:-1]
    check(2 <= len(lines) <= MAX_ROWS, "stress stream lacks a bounded start and finish")
    previous = (0, 0)
    for i, line in enumerate(lines):
        check(0 < len(line) <= 2048, "invalid stress event size")
        v = parse(line)
        expected = "start" if i == 0 else "finish" if i == len(lines) - 1 else "progress"
        keys = EVENT_FIELDS | run_keys | ({"status", "stop_reason"} if expected == "finish" else set())
        check(v.keys() == keys and type(v["event_schema_version"]) is int
              and v["event_schema_version"] == 1 and v["event"] == expected
              and type(v["sequence"]) is int and v["sequence"] == i, "invalid stress event sequence")
        check(v.get("run_id") == run_id, "stress event belongs to a different run")
        current = v["elapsed_monotonic_ms"], v["rounds_completed"]
        check(all(number(x) for x in current) and all(a <= b for a, b in zip(previous, current))
              and (i != 0 or current[1] == 0), "invalid stress event clock or round order")
        previous = current
    check(tuple(v[k] for k in STATUS_FIELDS) == tuple(s[k] for k in STATUS_FIELDS)
          and number(s.get("elapsed_monotonic_ms")) and v["elapsed_monotonic_ms"] <= s["elapsed_monotonic_ms"],
          "summary and terminal event disagree")
    duration_match = {}
    if expected_duration_secs is not None:
        check(type(expected_duration_secs) is int and 1 <= expected_duration_secs <= 1209600,
              "expected duration must be a whole second from 1 through 1209600")
        check(target is None, "expected duration supplied for a fixed-round run")
        reached = v["elapsed_monotonic_ms"] >= expected_duration_secs * 1000
        check(reason != "duration_limit" or reached,
              "terminal event ended before the independently selected duration")
        duration_match = {"expected_duration_secs": expected_duration_secs,
                          "duration_evidence": "reached" if reached else "not_reached"}
    workload_match = {}
    if expected_workloads is not None:
        check(type(expected_workloads) in (tuple, list) and 1 <= len(expected_workloads) <= len(UNITS)
              and all(type(name) is str and name in UNITS for name in expected_workloads)
              and len(expected_workloads) == len(set(expected_workloads)), "invalid selected workload set")
        metrics = s.get("workload_metrics")
        check(type(metrics) is dict and metrics.keys() == set(expected_workloads),
              "summary workload set differs from the independent selection")
        for name, row in metrics.items():
            check(type(row) is dict and row.keys() == {"unit", "count", "measured_ns"}
                  and row["unit"] == UNITS[name], "invalid workload unit or metric shape")
            for key in ("count", "measured_ns"):
                val = row[key]
                check(type(val) is str and re.fullmatch(r"0|[1-9][0-9]{0,38}", val)
                      and int(val) < 1 << 128, "invalid exact workload metric")
        workload_match = {"workload_set_binding": "matched", "expected_workloads": sorted(expected_workloads)}
    return {"schema_version": 1, "kind": "offline_stress_outcome_check", "status": status,
            "stop_reason": reason, "rounds_completed": rounds, "process_exit": exit_code,
            "summary_sha256": summary_digest, "events_sha256": events_digest,
            "workload_correctness": "not_assessed", "device_sampled": False,
            "run_id": run_id, "run_id_binding": "matched" if run_id else "unbound",
            **duration_match, **workload_match}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("summary", "events", "summary-sha256", "events-sha256"):
        cli.add_argument("--" + key, required=True)
    cli.add_argument("--exit-code", required=True, type=int)
    cli.add_argument("--run-id", help="independently selected controller run ID")
    cli.add_argument("--expected-duration-secs", type=int, help="independently recorded timed-run duration")
    cli.add_argument("--expected-workload", action="append", choices=tuple(UNITS))
    a = cli.parse_args()
    try:
        result = verify(read_bounded(a.summary, max_bytes=16384), read_bounded(a.events, max_bytes=MAX_STREAM),
                        a.summary_sha256, a.events_sha256, a.exit_code, a.run_id,
                        expected_duration_secs=a.expected_duration_secs, expected_workloads=a.expected_workload)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Stress outcome rejected: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
