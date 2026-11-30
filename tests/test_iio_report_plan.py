import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from plan_hub_iio_report import CONTRACT,plan

def capabilities():
    return {"capabilities_schema_version":1,"os_target":"linux",
            "contracts":{"iio_humidity_temperature":dict(CONTRACT)}}

class Preview(unittest.TestCase):
    def test_precisely_selected_preview(self):
        p=plan(capabilities(),"iio:device2",100)
        self.assertEqual(p["argv"],["iio","humidity-temperature","--device","iio:device2","--timeout-ms","100"])
        self.assertEqual(p["execution"],"none")
        self.assertEqual(p["hardware_availability"],"not_checked")
        self.assertEqual(p["offline_checker"]["expected_sha256"],"required_after_capture")
    def test_declared_contract_and_exact_selector_required(self):
        for dev in ("iio:device02","iio:device2; other","iio:device4294967296"):
            with self.assertRaises(ValueError):
                plan(capabilities(),dev,100)
        for key,value in (("raw_bus_fallback",0),("raw_bus_fallback",True),("schema",True),("sample_relation","atomic")):
            c=capabilities()
            c["contracts"]["iio_humidity_temperature"][key]=value
            with self.assertRaises(ValueError):
                plan(c,"iio:device2",100)
        with self.assertRaises(ValueError):
            plan(capabilities(),"iio:device2",30001)

    def test_cli_checks_selected_digest_before_emitting_preview(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "plan_hub_iio_report.py"
        with tempfile.TemporaryDirectory() as scratch:
            capture = Path(scratch) / "capabilities.json"
            payload = json.dumps(capabilities()).encode("utf-8")
            capture.write_bytes(payload)
            common = [sys.executable, "-B", str(script), "--capabilities", str(capture),
                      "--device", "iio:device2", "--capabilities-sha256"]
            good = subprocess.run(common + [hashlib.sha256(payload).hexdigest()],
                                  capture_output=True, text=True, timeout=5)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(json.loads(good.stdout)["capture"]["max_bytes"], 4096)
            bad = subprocess.run(common + ["0" * 64], capture_output=True, text=True, timeout=5)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(bad.stdout, "")
            self.assertIn("capabilities differ from expected sha-256", bad.stderr.lower())
