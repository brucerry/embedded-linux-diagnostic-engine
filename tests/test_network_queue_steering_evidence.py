from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_queue_steering import verify  # noqa: E402


class QueueSteeringEvidenceTest(unittest.TestCase):
    def capture(self, info, queue="tx-2", digest=None, interface="nic0"):
        raw = json.dumps(info).encode()
        return verify(raw, interface, queue, digest or hashlib.sha256(raw).hexdigest())

    def fixture(self):
        return {"schema_version": 1, "kind": "network_queue_steering", "interface": "nic0",
                "queue": "tx-2", "scope": "explicit_queue_only", "result": {"status": "observed",
                    "xps_cpu_indices": {"status": "unavailable"},
                    "xps_rx_queue_indices": {"status": "observed", "indices": []}}}

    def test_distinguishes_empty_mask_from_missing(self):
        packet = self.fixture()
        receipt = self.capture(packet)
        self.assertEqual(receipt["result"], packet["result"])
        self.assertEqual(receipt["traffic_steering"], "not_assessed")
        packet["result"] = {"status": "changed"}
        self.assertEqual(self.capture(packet)["result"], {"status": "changed"})

    def test_rejects_foreign_packet_and_wrong_digest(self):
        for interface, queue in (("nic1", "tx-2"), ("nic0", "rx-2"),
                                 ("../nic0", "tx-2"), ("nic0", "tx-02")):
            with self.assertRaisesRegex(ValueError, "selection"):
                self.capture(self.fixture(), interface=interface, queue=queue)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.capture(self.fixture(), digest="0"*64)

    def test_masks_are_direction_specific_unique_and_bounded(self):
        initial = self.fixture()
        mixed = deepcopy(initial)
        mixed["queue"] = "rx-2"
        with self.assertRaisesRegex(ValueError, "direction"):
            self.capture(mixed, queue="rx-2")
        for values in ([3, 2], [2, 2], [4096], [True], [-1], ["1"]):
            packet = deepcopy(initial)
            packet["result"]["xps_rx_queue_indices"]["indices"] = values
            with self.assertRaisesRegex(ValueError, "queue mask index"):
                self.capture(packet)
