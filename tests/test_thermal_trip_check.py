from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_thermal_trip import verify  # noqa: E402


class ThermalTripCheck(unittest.TestCase):
    def setUp(self):
        self.row = dict(schema_version=1, kind="linux_thermal_trip", zone="thermal_zone0", trip=0,
                        scope="kernel_trip_attributes_only", sample_relation="separate_reads",
                        state_change="none", status="zone_observed",
                        type={"status": "observed", "value": "passive"},
                        temperature_millicelsius={"status": "observed", "value": "-500"},
                        hysteresis_millicelsius={"status": "observed", "value": "0"})

    def run_report(self, row=None, zone="thermal_zone0", trip=0, expected=None):
        raw = json.dumps(self.row if row is None else row).encode()
        return verify(raw, zone, trip, sha256(raw).hexdigest() if expected is None else expected)

    def test_preserves_zero_negative_and_unavailable(self):
        out = self.run_report()
        self.assertFalse(out["host_sampled"])
        self.assertEqual(out["result"]["temperature_millicelsius"]["value"], "-500")
        self.assertEqual(out["result"]["hysteresis_millicelsius"]["value"], "0")
        self.row["hysteresis_millicelsius"] = {"status": "unavailable"}
        self.assertEqual(self.run_report()["result"]["hysteresis_millicelsius"], {"status": "unavailable"})
        for name in ("type", "temperature_millicelsius", "hysteresis_millicelsius"):
            del self.row[name]
        self.row["status"] = "changed"
        self.assertEqual(self.run_report()["result"], {"status": "changed"})

    def test_refuses_wrong_source_fields_and_range(self):
        for zone, trip, expected in (("thermal_zone1", 0, None), ("thermal_zone00", 0, None),
                                     ("thermal_zone0", 1, None), ("thermal_zone0", True, None),
                                     ("thermal_zone0", 0, "0" * 64)):
            with self.subTest(zone=zone, trip=trip, expected=expected), self.assertRaises(ValueError):
                self.run_report(zone=zone, trip=trip, expected=expected)
        for patch in ({"trip": False}, {"sample_relation": "atomic"}, {"status": "changed"},
                      {"type": {"status": "observed", "value": "a\nb"}},
                      {"temperature_millicelsius": {"status": "observed", "value": "2147483648"}},
                      {"temperature_millicelsius": {"status": "observed", "value": "-274000"}},
                      {"hysteresis_millicelsius": {"status": "observed", "value": "-0"}},
                      {"hysteresis_millicelsius": {"status": "unavailable", "value": "0"}},
                      {"hysteresis_millicelsius": {}}, {"policy_validated": True}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.run_report({**deepcopy(self.row), **patch})
        raw = b'{"status":"changed","status":"observed"}'
        with self.assertRaises(ValueError):
            verify(raw, "thermal_zone0", 0, sha256(raw).hexdigest())
