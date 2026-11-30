import hashlib
import json
from pathlib import Path
import sys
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
