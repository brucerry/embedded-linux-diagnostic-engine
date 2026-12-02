import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_carrier_directions import verify


class NetworkCarrierDirectionsEvidenceTest(unittest.TestCase):
    def packet(self):
        return {"schema_version": 1, "kind": "network_carrier_directions",
                "interface": "eth0", "status": "observed", "sample_relation": "separate_reads",
                "carrier_up_count": {"status": "observed", "value": "0"},
                "carrier_down_count": {"status": "unavailable"}}

    def invoke(self, data, interface="eth0", digest=None):
        raw = data if type(data) is bytes else json.dumps(data).encode()
        return verify(raw, interface, digest or hashlib.sha256(raw).hexdigest())

    def test_no_counter_delta_or_device_claim(self):
        got = self.invoke(self.packet())
        self.assertEqual(got["carrier_up_count"]["value"], "0")
        self.assertEqual(got["carrier_down_count"], {"status": "unavailable"})
        self.assertFalse(got["device_sampled"])
        self.assertEqual(got["counter_delta"], "not_assessed")

    def test_digest_and_interface(self):
        for iface, digest in (("eth1", None), ("../eth0", None), ("eth0", "0" * 64)):
            with self.subTest(iface=iface, digest=digest), self.assertRaises(ValueError):
                self.invoke(self.packet(), iface, digest)

    def test_canonical_u64_and_withheld_values(self):
        for bad in (0, True, "+1", "-1", "00", "18446744073709551616"):
            p = self.packet()
            p["carrier_up_count"]["value"] = bad
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.invoke(p)
        p = self.packet()
        p["carrier_up_count"]["value"] = "18446744073709551615"
        self.assertEqual(self.invoke(p)["carrier_up_count"]["value"], "18446744073709551615")
        p["carrier_down_count"]["value"] = "0"
        with self.assertRaises(ValueError):
            self.invoke(p)

    def test_rejects_mismatched_observation_and_duplicates(self):
        p = self.packet()
        p["status"] = "changed"
        with self.assertRaises(ValueError):
            self.invoke(p)
        for name in ("carrier_up_count", "carrier_down_count", "sample_relation"):
            del p[name]
        self.assertNotIn("carrier_up_count", self.invoke(p))
        with self.assertRaises(ValueError):
            self.invoke(b'{"status":"observed","status":"unavailable"}')
