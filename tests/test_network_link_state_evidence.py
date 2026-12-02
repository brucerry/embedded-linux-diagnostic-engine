import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_link_state import verify


class NetworkLinkStateEvidenceTest(unittest.TestCase):
    def report(self):
        return {"schema_version": 1, "kind": "network_link_state", "interface": "eth0",
                "status": "observed", "sample_relation": "separate_reads",
                "carrier": {"status": "observed", "value": True},
                "driver_dormant": {"status": "observed", "value": False},
                "driver_testing": {"status": "unavailable"},
                "link_mode": {"status": "observed", "value": "dormant"},
                "operstate": {"status": "observed", "value": "unknown"}}

    def invoke(self, payload, interface="eth0", digest=None):
        raw = payload if type(payload) is bytes else json.dumps(payload).encode()
        return verify(raw, interface, digest or hashlib.sha256(raw).hexdigest())

    def test_observations_do_not_imply_connectivity(self):
        result = self.invoke(self.report())
        self.assertFalse(result["connectivity_evaluated"])
        self.assertFalse(result["device_sampled"])
        self.assertTrue(result["carrier"]["value"])
        self.assertFalse(result["driver_dormant"]["value"])
        self.assertEqual(result["driver_testing"], {"status": "unavailable"})
        self.assertEqual(result["operstate"]["value"], "unknown")
        self.assertEqual(result["link_mode"]["value"], "dormant")

    def test_refuses_scope_and_scalar_confusion(self):
        for field, value in (("carrier", 1), ("driver_dormant", "false"),
                             ("link_mode", "up"), ("operstate", "default")):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                data = self.report()
                data[field] = {"status": "observed", "value": value}
                self.invoke(data)
        data = self.report()
        data["driver_testing"]["value"] = False
        with self.assertRaises(ValueError):
            self.invoke(data)
        data = self.report()
        data["sample_relation"] = "atomic"
        with self.assertRaises(ValueError):
            self.invoke(data)

    def test_rejects_extra_fields_and_validates_withheld_status(self):
        data = self.report()
        data["address"] = "02:00:00:00:00:01"
        with self.assertRaises(ValueError):
            self.invoke(data)
        withheld = {k: data[k] for k in ("schema_version", "kind", "interface")}
        withheld["status"] = "changed"
        self.assertNotIn("carrier", self.invoke(withheld))
        withheld["carrier"] = data["carrier"]
        with self.assertRaises(ValueError):
            self.invoke(withheld)

    def test_rejects_wrong_identity_digest_and_duplicate_keys(self):
        for interface, digest in (("eth1", None), ("../eth0", None), ("eth0", "0" * 64)):
            with self.subTest(interface=interface), self.assertRaises(ValueError):
                self.invoke(self.report(), interface, digest)
        with self.assertRaises(ValueError):
            self.invoke(b'{"status":"observed","status":"changed"}')
