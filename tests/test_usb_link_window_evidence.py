import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_usb_link_window_evidence import verify

BASE = {"schema_version": 1, "kind": "usb_device_link_window",
        "device": "1-3.2", "requested_wait_ms": 250, "throughput_measured": False}
OBSERVED = dict(BASE, status="observed", continuity="same_observed_sysfs_registration",
                before_mbps="1.5", after_mbps="480")
REFUSED = dict(BASE, status="not_comparable", reason="registration_changed_or_unavailable")


def run(doc, device="1-3.2", ms=250, digest=None):
    b = json.dumps(doc).encode()
    return verify(b, device, ms, digest or hashlib.sha256(b).hexdigest())


class UsbLinkWindowEvidence(unittest.TestCase):
    def test_observed_values_do_not_claim_physical_identity(self):
        receipt = run(OBSERVED)
        self.assertEqual(receipt["before_mbps"], "1.5")
        self.assertEqual(receipt["after_mbps"], "480")
        self.assertFalse(receipt["physical_identity_verified"])
        self.assertFalse(receipt["throughput_measured"])

    def test_refusal_carries_no_partial_speeds(self):
        self.assertEqual(run(REFUSED)["status"], "not_comparable")
        self.assertNotIn("before_mbps", run(REFUSED))
        with self.assertRaises(ValueError):
            run(dict(REFUSED, before_mbps="480"))

    def test_wrong_pin_or_contract_is_rejected(self):
        for doc, args in (
            (OBSERVED, {"digest": "0"*64}), (OBSERVED, {"device": "1-3"}),
            (OBSERVED, {"ms": 500}), (dict(OBSERVED, after_mbps=480), {}),
            (dict(OBSERVED, continuity="same_model"), {}),
            (dict(OBSERVED, throughput_measured=True), {}),
        ):
            with self.subTest(doc=doc, args=args), self.assertRaises(ValueError):
                run(doc, **args)

    def test_shared_consumer_examples(self):
        root = Path(__file__).resolve().parent / "fixtures/usb-link-window"
        for label in ("observed", "not-comparable"):
            with self.subTest(label=label):
                expected = json.loads((root / (label + "-receipt.json")).read_bytes())
                actual = verify((root / (label + "-report.json")).read_bytes(),
                                "1-3.2", 250, expected["report_sha256"])
                self.assertEqual(actual, expected)
