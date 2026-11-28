import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_queue_evidence import verify


def check(state="observed", interface="p0", digest=None, **fields):
    raw = json.dumps({"schema_version": 1, "kind": "network_queue_topology",
                      "interface": "p0", "status": state, **fields}).encode()
    return verify(raw, interface, digest or hashlib.sha256(raw).hexdigest())


class QueueEvidence(unittest.TestCase):
    def test_sparse_and_withheld_states_remain_distinct(self):
        self.assertEqual(check(rx_queue_ids=[2, 12], tx_queue_ids=[0])["rx_queue_ids"], [2, 12])
        self.assertNotIn("rx_queue_ids", check(state="changed"))
        self.assertEqual(check(state="limit_exceeded")["hardware_capacity"], "not_assessed")

    def test_refuses_tampered_or_impossible_reports(self):
        for ids in ([True], [1, 1], [10, 1], [-1], [1 << 32], list(range(1025)), []):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                check(rx_queue_ids=ids, tx_queue_ids=[])
        for kwargs in ({"interface": "p1"}, {"digest": "0" * 64}, {"rx_queue_ids": []}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                check(state="unavailable", **kwargs)
