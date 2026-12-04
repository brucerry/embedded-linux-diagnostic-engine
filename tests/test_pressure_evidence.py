import copy
import hashlib
import json
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pressure_evidence import LIMIT, verify


def verify_data(value, evidence="snapshot", **kwargs):
    raw = json.dumps(value).encode()
    return verify(raw, hashlib.sha256(raw).hexdigest(), evidence=evidence, **kwargs)


def snapshot():
    row = dict(status="observed", total_stall_us="0",
               avg10_percent="0.00", avg60_percent="0.00", avg300_percent="0.00")
    return {"schema_version": 1, "scope": "system_proc_pressure",
            "cpu": {"status": "observed", "some": row, "full": {"status": "not_applicable"}},
            "memory": {"status": "unavailable"}, "io": {"status": "inaccessible"}}


def series():
    return dict(schema_version=1, kind="linux_pressure_series", scope="single_process",
                sample_count=2, requested_gap_ms=100, workload_execution="none",
                samples=[dict(index=i, started_monotonic_ms=i*101,
                              finished_monotonic_ms=i*101+1, pressure=snapshot())
                         for i in range(2)])


class PressureEvidence(unittest.TestCase):
    def test_snapshot_stays_passive_and_does_not_erase_absence(self):
        r = verify_data(snapshot())
        self.assertEqual(r["resource_status"],
                         {"cpu": ["observed"], "memory": ["unavailable"], "io": ["inaccessible"]})
        self.assertFalse(r["device_sampled"])
        self.assertEqual(r["origin"], "not_verified")
        self.assertEqual(r["rate"], "not_assessed")

    def test_series_bound_to_exact_requested_plan(self):
        s = series()
        r = verify_data(s, "series", expected_samples=2, expected_gap_ms=100)
        self.assertEqual(r["sample_count"], 2)
        for count, gap in ((2, 101), (3, 100), (True, 100), (2, True)):
            with self.assertRaises(ValueError):
                verify_data(s, "series", expected_samples=count, expected_gap_ms=gap)
        with self.assertRaises(ValueError):
            verify_data(s, "series")
        with self.assertRaises(ValueError):
            verify_data(snapshot(), expected_samples=2)

    def test_refuse_wrong_scope_and_forged_samples(self):
        s = series()
        variants = []
        for field, value in (("kind", "other"), ("scope", "other"), ("workload_execution", "run")):
            variants.append(dict(s, **{field: value}))
        for field, value in (("index", True), ("started_monotonic_ms", 100),
                             ("finished_monotonic_ms", 1 << 128)):
            x = copy.deepcopy(s)
            x["samples"][1][field] = value
            variants.append(x)
        for variant in variants:
            with self.assertRaises(ValueError):
                verify_data(variant, "series", expected_samples=2, expected_gap_ms=100)
        v = snapshot()
        v["cpu"]["full"] = v["cpu"]["some"]
        with self.assertRaises(ValueError):
            verify_data(v)

    def test_cli_binds_synthetic_fixture_to_selected_bytes(self):
        root = Path(__file__).resolve().parents[1]
        chosen = root / "tests/fixtures/pressure/synthetic-series.json"
        command = [sys.executable, "-B", str(root / "scripts/check_pressure_evidence.py"),
                   "--evidence", "series", "--expected-samples", "2", "--expected-gap-ms", "100",
                   "--expected-sha256", "c7d596178d461c18a815dbfbe2e647be2c432d7906e80c3e1774d82eae6660f8", "--report"]
        good = subprocess.run([*command, str(chosen)], text=True, capture_output=True, timeout=5)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["resource_status"]["io"], ["unavailable"] * 2)
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "changed.json"
            p.write_bytes(chosen.read_bytes() + b" ")
            bad = subprocess.run([*command, str(p)], text=True, capture_output=True, timeout=5)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(bad.stdout, "")
            self.assertIn("differs from selected SHA-256", bad.stderr)
            link = Path(temp) / "link.json"
            link.symlink_to(chosen)
            bad = subprocess.run([*command, str(link)], text=True, capture_output=True, timeout=5)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(bad.stdout, "")

    def test_refuse_wrong_digest_duplicate_keys_and_bounds(self):
        for raw in (b'{"schema_version": 1, "schema_version": 1}', b'x' * (LIMIT+1), b'null'):
            with self.assertRaises(ValueError):
                verify(raw, hashlib.sha256(raw).hexdigest(), evidence="snapshot")
        with self.assertRaises(ValueError):
            verify(json.dumps(snapshot()).encode(), "0"*64, evidence="snapshot")


if __name__ == "__main__":
    unittest.main()
