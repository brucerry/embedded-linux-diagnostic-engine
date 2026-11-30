import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_redfish_electrical_capture import decode


class RedfishElectricalTest(unittest.TestCase):
    def sample(self, **changes):
        return json.dumps({"@odata.type": "#Sensor.v1_11_0.Sensor", "Id": "rail1",
                           "ReadingType": "Voltage", "ReadingUnits": "V", "Reading": 0,
                           **changes}).encode()

    def test_voltage_zero_and_signed_current(self):
        self.assertEqual(decode(self.sample(), "rail1", "voltage")["reading"],
                         {"status": "reported", "value_volts": "0"})
        data = self.sample(ReadingType="Current", ReadingUnits="A", Reading=-0.625)
        self.assertEqual(decode(data, "rail1", "current")["reading"],
                         {"status": "reported", "value_amperes": "-0.625"})

    def test_no_unit_conversion_or_missing_value_inference(self):
        for changes, status in (({"ReadingUnits": "mV"}, "unsupported_type_or_unit"),
                                ({"ReadingType": "Current"}, "unsupported_type_or_unit"),
                                ({"Reading": None}, "unavailable"),
                                ({"Reading": False}, "invalid")):
            self.assertEqual(decode(self.sample(**changes), "rail1", "voltage")["reading"],
                             {"status": status})

    def test_hash_selection_scope_and_output_minimization(self):
        raw = self.sample(Oem={"serial": "synthetic-identifier"}, Actions={"#reset": {}})
        digest = hashlib.sha256(raw).hexdigest()
        receipt = decode(raw, "rail1", "voltage", digest)
        self.assertFalse(receipt["actions_performed"])
        self.assertEqual(receipt["live_request"], "not_performed")
        self.assertEqual(receipt["physical_identity"], "not_verified")
        self.assertEqual(receipt["electrical_health"], "not_assessed")
        self.assertNotIn("synthetic-identifier", json.dumps(receipt))
        self.assertNotIn("#reset", json.dumps(receipt))
        for row, sensor, amount in ((raw+b" ", "rail1", "voltage"),
                                   (raw, "rail2", "voltage"),
                                   (raw, "rail1", "watts")):
            with self.assertRaises(ValueError):
                decode(row, sensor, amount, digest)

    def test_exact_minimal_contract_for_future_consumers(self):
        raw = self.sample(Reading=12.375, Oem={"private": "ignored"}, Actions={"Reset": {}})
        digest = hashlib.sha256(raw).hexdigest()
        expected = {
            "schema_version": 1,
            "kind": "redfish_saved_electrical_decode",
            "quantity": "voltage",
            "sensor_id": "rail1",
            "reading": {"status": "reported", "value_volts": "12.375"},
            "capture_sha256": digest,
            "digest_selection": "matched",
            "physical_identity": "not_verified",
            "freshness": "not_assessed",
            "electrical_health": "not_assessed",
            "live_request": "not_performed",
            "actions_performed": False,
        }
        self.assertEqual(decode(raw, "rail1", "voltage", digest), expected)
        expected["digest_selection"] = "unbound"
        self.assertEqual(decode(raw, "rail1", "voltage"), expected)

    def test_cli_from_unrelated_directory_checks_raw_bytes(self):
        cli = Path(__file__).resolve().parents[1] / "scripts/check_redfish_electrical_capture.py"
        with tempfile.TemporaryDirectory() as cwd:
            path = Path(cwd) / "sensor.json"
            raw = (b'{"@odata.type":"#Sensor.v1_11_0.Sensor","Id":"rail1",'
                   b'"ReadingType":"Current","ReadingUnits":"A","Reading":-0.6250,'
                   b'"Actions":{"x":42},"Oem":{"serial":"synthetic-only"}}')
            path.write_bytes(raw)
            cmd = [sys.executable, "-B", str(cli), "--capture", str(path), "--sensor-id", "rail1",
                   "--quantity", "current", "--expected-sha256", hashlib.sha256(raw).hexdigest()]
            valid = subprocess.run(cmd, cwd=cwd, capture_output=True, check=True, timeout=5)
            self.assertEqual(json.loads(valid.stdout)["reading"],
                             {"status": "reported", "value_amperes": "-0.6250"})
            self.assertNotIn(b"synthetic-only", valid.stdout)
            path.write_bytes(raw+b" ")
            invalid = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=5)
            self.assertEqual((invalid.returncode, invalid.stdout), (1, b""))

    def test_refuses_conflicting_duplicate_reading_even_with_matching_digest(self):
        raw = self.sample().replace(b'"Reading": 0', b'"Reading": 0, "Reading": 1')
        with self.assertRaises(ValueError):
            decode(raw, "rail1", "voltage", hashlib.sha256(raw).hexdigest())

    def test_golden_saved_electrical_exchange(self):
        base = Path(__file__).resolve().parent
        fixture = base / "fixtures/redfish-electrical"
        capture = fixture / "sensor.json"
        expected = json.loads((fixture / "expected.json").read_text())
        digest = hashlib.sha256(capture.read_bytes()).hexdigest()
        self.assertEqual(digest, expected["capture_sha256"])
        cli = base.parent / "scripts/check_redfish_electrical_capture.py"
        with tempfile.TemporaryDirectory() as cwd:
            cmd = [sys.executable, "-B", str(cli), "--capture", str(capture),
                   "--sensor-id", "fixture-rail", "--quantity", "voltage",
                   "--expected-sha256", digest]
            process = subprocess.run(cmd, cwd=cwd, capture_output=True, check=True, timeout=5)
        self.assertEqual(json.loads(process.stdout), expected)

    def test_golden_unavailable_current_does_not_become_zero(self):
        base = Path(__file__).resolve().parent
        fixture = base / "fixtures/redfish-electrical"
        raw = (fixture / "sensor-unavailable.json").read_bytes()
        expected = json.loads((fixture / "expected-unavailable.json").read_text())
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(digest, expected["capture_sha256"])
        result = decode(raw, "fixture-rail", "current", digest)
        self.assertEqual(result, expected)
        self.assertEqual(result["reading"], {"status": "unavailable"})
