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
    def check(self, summary, events, exit_code=1, run_id=None):
        raw_s = json.dumps(summary).encode()
        raw_e = b"".join(json.dumps(row).encode() + b"\n" for row in events)
        return verify(raw_s, raw_e, sha256(raw_s).hexdigest(), sha256(raw_e).hexdigest(), exit_code, run_id)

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
