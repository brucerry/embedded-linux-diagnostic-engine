import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_interface_limits import verify


class NetworkInterfaceLimitsEvidenceTest(unittest.TestCase):
    def packet(self):
        return {"schema_version": 1, "kind": "network_interface_limits",
                "interface": "eth0", "status": "observed", "sample_relation": "separate_reads",
                "tx_queue_len_packets": {"status": "observed", "value": "0"},
                "mtu_bytes": {"status": "unavailable"}}

    def invoke(self, data, interface="eth0", digest=None):
        raw = data if type(data) is bytes else json.dumps(data).encode()
        return verify(raw, interface, digest or hashlib.sha256(raw).hexdigest())

    def test_no_throughput_or_device_claim(self):
        got = self.invoke(self.packet())
        self.assertEqual(got["tx_queue_len_packets"]["value"], "0")
        self.assertEqual(got["mtu_bytes"], {"status": "unavailable"})
        self.assertFalse(got["device_sampled"])
        self.assertEqual(got["throughput"], "not_assessed")
        self.assertEqual(got["path_mtu"], "not_assessed")

    def test_digest_and_interface(self):
        for iface, digest in (("eth1", None), ("../eth0", None), ("eth0", "0" * 64)):
            with self.subTest(iface=iface, digest=digest), self.assertRaises(ValueError):
                self.invoke(self.packet(), iface, digest)

    def test_canonical_u64_and_withheld_values(self):
        for bad in (0, True, "+1", "-1", "00", "18446744073709551616"):
            p = self.packet()
            p["tx_queue_len_packets"]["value"] = bad
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.invoke(p)
        p = self.packet()
        p["tx_queue_len_packets"]["value"] = "18446744073709551615"
        self.assertEqual(self.invoke(p)["tx_queue_len_packets"]["value"], "18446744073709551615")
        p["mtu_bytes"]["value"] = "0"
        with self.assertRaises(ValueError):
            self.invoke(p)

    def test_rejects_mismatched_observation_and_duplicates(self):
        p = self.packet()
        p["status"] = "changed"
        with self.assertRaises(ValueError):
            self.invoke(p)
        for name in ("tx_queue_len_packets", "mtu_bytes", "sample_relation"):
            del p[name]
        self.assertNotIn("tx_queue_len_packets", self.invoke(p))
        with self.assertRaises(ValueError):
            self.invoke(b'{"status":"observed","status":"unavailable"}')
