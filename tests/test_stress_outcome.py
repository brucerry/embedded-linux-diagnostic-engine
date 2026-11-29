from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_stress_outcome import verify


def document(**overrides):
    return {"summary_schema_version": 1, "kind": "stress_auto", "status": "cancelled",
            "stop_reason": "stdin_closed", "target_rounds": 2, "rounds_completed": 1,
            "final_partial_rounds": 0, "elapsed_monotonic_ms": 30, **overrides}


def event(seq, kind, ticks, rounds, **fields):
    return {"event_schema_version": 1, "sequence": seq, "event": kind,
            "elapsed_monotonic_ms": ticks, "rounds_completed": rounds, **fields}


def stream(status="cancelled", reason="stdin_closed", rounds=1):
    return [event(0, "start", 0, 0), event(1, "finish", 20, rounds,
                                         status=status, stop_reason=reason)]


class StressOutcome(unittest.TestCase):
    def check(self, summary, events, exit_code=1, run_id=None, **opts):
        raw_s = json.dumps(summary).encode()
        raw_e = b"".join(json.dumps(row).encode() + b"\n" for row in events)
        return verify(raw_s, raw_e, sha256(raw_s).hexdigest(), sha256(raw_e).hexdigest(), exit_code, run_id, **opts)

    def test_completed_and_cancelled_remain_distinct(self):
        self.assertEqual(self.check(document(), stream())["status"], "cancelled")
        s = document(status="completed", stop_reason="round_target", target_rounds=1)
        e = stream("completed", "round_target")
        self.assertEqual(self.check(s, e, 0)["status"], "completed")
        self.assertEqual(self.check(s, e, 0)["workload_correctness"], "not_assessed")

    def test_mismatched_exit_relabelled_finished_or_missing_terminal_event_rejected(self):
        for s, e, code in ((document(), stream(), 0), (document(target_rounds=1), stream(), 1),
                           (document(), stream()[:1], 1), (document(), stream(rounds=True), 1),
                           (document(), stream("failed", "execution_error"), 1),
                           (document(), [stream()[1], stream()[0]], 1)):
            with self.subTest(summary=s, events=e, exit_code=code), self.assertRaises(ValueError):
                self.check(s, e, code)

    def test_changed_digest_and_incomplete_line_rejected(self):
        s = json.dumps(document()).encode()
        raw_e = b"\n".join(json.dumps(row).encode() for row in stream())
        with self.assertRaisesRegex(ValueError, "incomplete last line"):
            verify(s, raw_e, sha256(s).hexdigest(), sha256(raw_e).hexdigest(), 1)
        with self.assertRaisesRegex(ValueError, "differs from selected bytes"):
            verify(s, raw_e, sha256(s).hexdigest(), sha256(raw_e + b"\n").hexdigest(), 1)

    def test_bound_records_require_the_independent_exact_run_id_in_every_row(self):
        run = "a" * 32
        events = [dict(row, run_id=run) for row in stream()]
        summary = document(run_id=run)
        self.assertEqual(self.check(summary, events, run_id=run)["run_id_binding"], "matched")
        with self.assertRaisesRegex(ValueError, "select it separately"):
            self.check(summary, events)
        with self.assertRaisesRegex(ValueError, "different run"):
            self.check(summary, events, run_id="b" * 32)
        events[1]["run_id"] = "b" * 32
        with self.assertRaisesRegex(ValueError, "different run"):
            self.check(summary, events, run_id=run)

    def test_bind_timed_outcome_to_expected_duration(self):
        s = document(status="completed", stop_reason="duration_limit",
                     target_rounds=None, elapsed_monotonic_ms=5001)
        e = stream("completed", "duration_limit")
        e[-1]["elapsed_monotonic_ms"] = 4999
        with self.assertRaisesRegex(ValueError, "ended before"):
            self.check(s, e, 0, expected_duration_secs=5)
        e[-1]["elapsed_monotonic_ms"] = 5000
        self.assertEqual(self.check(s, e, 0, expected_duration_secs=5)["duration_evidence"], "reached")
        c = document(target_rounds=None)
        self.assertEqual(self.check(c, stream(), expected_duration_secs=5)["duration_evidence"],
                         "not_reached")
        with self.assertRaisesRegex(ValueError, "fixed-round"):
            self.check(document(), stream(), expected_duration_secs=5)
        for value in (0, True, 1209601):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "whole second"):
                self.check(s, e, 0, expected_duration_secs=value)

    def test_bind_workload_metric_names_and_units(self):
        metrics = {"cpu": {"unit": "iterations", "count": "0", "measured_ns": "0"}}
        summary = document(workload_metrics=metrics)
        result = self.check(summary, stream(), expected_workloads=["cpu"])
        self.assertEqual(result["expected_workloads"], ["cpu"])
        for selection in (["cpu", "ram"], ["ram"], ["cpu", "cpu"], [], ["unknown"]):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.check(summary, stream(), expected_workloads=selection)
        self.assertEqual(self.check(summary, stream())["status"], "cancelled")
        metrics["cpu"]["unit"] = "bytes_copied"
        with self.assertRaisesRegex(ValueError, "workload unit"):
            self.check(summary, stream(), expected_workloads=["cpu"])
        metrics["cpu"]["unit"], metrics["cpu"]["count"] = "iterations", True
        with self.assertRaisesRegex(ValueError, "exact workload metric"):
            self.check(summary, stream(), expected_workloads=["cpu"])

    def test_two_week_progress_budget_accepts_a_complete_bound_stream(self):
        # Model the maximum event count, not a physical two-week soak.
        run = "d" * 32
        interval_ms = 300_000
        max_progress = 14 * 24 * 60 * 60 * 1000 // interval_ms
        elapsed = max_progress * interval_ms
        summary = document(status="completed", stop_reason="duration_limit",
                           target_rounds=None, rounds_completed=max_progress,
                           elapsed_monotonic_ms=elapsed, run_id=run)
        events = [event(0, "start", 0, 0, run_id=run)]
        events += [event(i, "progress", i * interval_ms, i, run_id=run)
                   for i in range(1, max_progress + 1)]
        events.append(event(max_progress + 1, "finish", elapsed, max_progress,
                            status="completed", stop_reason="duration_limit", run_id=run))
        result = self.check(summary, events, 0, run, expected_duration_secs=1209600)
        self.assertEqual(result["rounds_completed"], max_progress)
        self.assertEqual(result["run_id_binding"], "matched")

        events.insert(-1, event(max_progress + 1, "progress", elapsed, max_progress,
                                run_id=run))
        events[-1]["sequence"] += 1
        with self.assertRaisesRegex(ValueError, "bounded start and finish"):
            self.check(summary, events, 0, run)
