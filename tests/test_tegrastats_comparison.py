import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from compare_tegrastats_evidence import compare


def observation(value):
    return {"status": "unavailable"} if value is None else {"status": "observed", "value": value}


def pack(util, temp, *, rail="VDD_GPU_SOC", power=None):
    return json.dumps({
        "schema_version": 1, "kind": "jetson_tegrastats_capture", "live_query": "not_performed",
        "capture_identity": "unverified", "gpu_utilization_percent": observation(util),
        "gpu_temperature_millicelsius": observation(temp),
        "gpu_frequency_mhz": observation([100, 200]),
        "selected_rail": ({"label": rail, "observation": observation(power)} if rail else None),
    }).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class TegrastatsComparison(unittest.TestCase):
    def test_zero_missing_and_ordered_difference(self):
        a = pack(0, None, power={"instant_mw": 15, "average_mw": 6})
        b = pack(0, 2000, power={"instant_mw": 11, "average_mw": 7})
        out = compare(a, b, before_sha256=digest(a), after_sha256=digest(b), rail="VDD_GPU_SOC")
        self.assertEqual(out["metrics"]["gpu_utilization_percent"]["delta"], 0)
        self.assertEqual(out["metrics"]["gpu_temperature_millicelsius"], {
            "before": {"status": "unavailable"}, "after": {"status": "observed", "value": 2000},
            "status": "not_comparable", "reason": "observation_unavailable",
        })
        self.assertEqual(out["metrics"]["gpu_frequency_mhz"]["reason"], "engine_identity_unverified")
        self.assertEqual(out["selected_rail"]["delta_mw"], {"instant_mw": -4, "average_mw": 1})
        self.assertEqual(out["gpu_power_scope"], "not_inferred")
        self.assertEqual(out["same_device"], "not_established")
        self.assertFalse(out["device_sampled"])

    def test_refuses_wrong_rail_and_changed_digest(self):
        a = pack(0, 1000)
        b = pack(1, 2000, rail="VDD_OTHER")
        with self.assertRaisesRegex(ValueError, "different rail"):
            compare(a, b, before_sha256=digest(a), after_sha256=digest(b), rail="VDD_GPU_SOC")
        with self.assertRaisesRegex(ValueError, "differs from the selected SHA-256"):
            compare(a, b, before_sha256=digest(b), after_sha256=digest(a), rail="VDD_GPU_SOC")

    def test_cli_accepts_no_rail_and_rejects_changed_bytes(self):
        a, b = pack(1, 10000, rail=None), pack(2, 9000, rail=None)
        with tempfile.TemporaryDirectory() as tmp:
            before, after = Path(tmp) / "before.json", Path(tmp) / "after.json"
            before.write_bytes(a)
            after.write_bytes(b)
            args = [sys.executable, "-B", str(SCRIPTS / "compare_tegrastats_evidence.py"),
                    "--before", str(before), "--after", str(after),
                    "--before-sha256", digest(a), "--after-sha256", digest(b)]
            result = subprocess.run(args, cwd=tmp, check=True, capture_output=True, timeout=5)
            out = json.loads(result.stdout)
            self.assertEqual(out["metrics"]["gpu_temperature_millicelsius"]["delta"], -1000)
            self.assertIsNone(out["selected_rail"])
            after.write_bytes(b + b" ")
            refused = subprocess.run(args, cwd=tmp, capture_output=True, timeout=5)
            self.assertEqual(refused.returncode, 1)
            self.assertFalse(refused.stdout)
