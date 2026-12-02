import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_cpufreq_stats_evidence import MAX_BYTES, verify


def sample():
    return dict(schema_version=1, kind="cpufreq_stats", policy="policy0", status="observed",
                sample_relation="separate_reads", continuity="not_assessed",
                total_transitions={"status": "observed", "value": "0"},
                time_in_state={"status": "observed", "rows": [
                    {"frequency_khz": "800000", "user_time_ticks": "18446744073709551615"},
                    {"frequency_khz": "3000000", "user_time_ticks": "0"},
                ]})


def encode(row):
    return json.dumps(row).encode()


class CPUFreqStatsEvidence(unittest.TestCase):
    def test_preserves_counters_and_does_not_infer_throttling(self):
        row = sample()
        raw = encode(row)
        result = verify(raw, "policy0", hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["fields"], {k: row[k] for k in ("time_in_state", "total_transitions")})
        self.assertEqual(result["digest_selection"], "matched")
        self.assertEqual(result["continuity"], "not_assessed")
        self.assertEqual(result["throttling"], "not_assessed")
        self.assertIs(result["device_sampled"], False)

    def test_unavailable_and_changed_distinct_from_zero(self):
        for status in ("changed", "invalid", "unavailable", "inaccessible"):
            bare = dict(schema_version=1, kind="cpufreq_stats", policy="policy0", status=status)
            self.assertEqual(verify(encode(bare), "policy0")["fields"], {})
            with self.assertRaises(ValueError):
                verify(encode(dict(bare, time_in_state={})), "policy0")
        row = dict(sample(), total_transitions={"status": "unavailable"})
        self.assertEqual(verify(encode(row), "policy0")["fields"]["total_transitions"],
                         {"status": "unavailable"})

    def test_rejects_duplicate_unsorted_out_of_range_and_oversized_rows(self):
        rows = sample()["time_in_state"]["rows"]
        bad = [[], rows[::-1], [rows[0], rows[0]], [dict(rows[0], frequency_khz="0")],
               [dict(rows[0], frequency_khz="08")], [dict(rows[0], user_time_ticks=1)],
               [dict(rows[0], user_time_ticks="18446744073709551616")],
               [dict(rows[0], user_time_ticks="-1")], [dict(rows[0], status="observed")],
               [{"frequency_khz": str(x), "user_time_ticks": "0"} for x in range(1, 130)]]
        for candidate in bad:
            raw = encode(dict(sample(), time_in_state={"status": "observed", "rows": candidate}))
            with self.subTest(rows=len(candidate)), self.assertRaises(ValueError):
                verify(raw, "policy0")

    def test_rejects_wrong_provenance_and_json_shapes(self):
        raw = encode(sample())
        for data, policy, sha in [(raw, "policy1", None), (raw, "policy00", None),
                                  (raw, "policy0", "0" * 64),
                                  (raw, "policy0", "A" * 64),
                                  (b'{"policy":1,"policy":2}', "policy0", None),
                                  (b"x" * (MAX_BYTES + 1), "policy0", None),
                                  (encode(dict(sample(), schema_version=True)), "policy0", None),
                                  (encode(dict(sample(), continuity="verified")), "policy0", None)]:
            with self.subTest(policy=policy), self.assertRaises(ValueError):
                verify(data, policy, sha)

    def test_command_validates_exact_file_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "capture.json"
            path.write_bytes(encode(sample()))
            def run(report):
                return subprocess.run([sys.executable, "-B", str(SCRIPTS/"check_cpufreq_stats_evidence.py"),
                                       "--report", str(report), "--policy", "policy0"],
                                      capture_output=True, timeout=5)
            self.assertEqual(json.loads(run(path).stdout)["digest_selection"], "unbound")
            alias = path.with_name("aliased.json")
            alias.symlink_to(path)
            result = run(alias)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
