from copy import deepcopy
from pathlib import Path
import hashlib
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_irq_counts import verify  # noqa: E402


class IrqCountsEvidenceTest(unittest.TestCase):
    def fixture(self):
        return {"schema_version": 1, "kind": "linux_irq_counts", "irq": 7,
                "scope": "explicit_irq_only", "sample_relation": "single_proc_read",
                "result": {"status": "observed", "cpus": [
                    {"cpu": 0, "count": "0"}, {"cpu": 9, "count": "18446744073709551615"}]}}

    def capture(self, packet, irq=7, digest=None):
        raw = json.dumps(packet).encode()
        return verify(raw, irq, digest or hashlib.sha256(raw).hexdigest())

    def test_preserves_wide_counts_and_absence(self):
        packet = self.fixture()
        receipt = self.capture(packet)
        self.assertEqual(receipt["result"], packet["result"])
        self.assertEqual(receipt["rate"], "not_calculated")
        self.assertEqual(receipt["device_attribution"], "not_assessed")
        packet["result"] = {"status": "unavailable"}
        self.assertEqual(self.capture(packet)["result"], {"status": "unavailable"})
        packet["result"]["cpus"] = []
        with self.assertRaisesRegex(ValueError, "withheld"):
            self.capture(packet)

    def test_rejects_other_selection_and_digest(self):
        with self.assertRaisesRegex(ValueError, "selection"):
            self.capture(self.fixture(), irq=9)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.capture(self.fixture(), digest="0" * 64)

    def test_rejects_bad_rows_or_bounds(self):
        base = self.fixture()
        rows = base["result"]["cpus"]
        for invalid in ([], list(reversed(rows)), [rows[0]] * 4097,
                        [{"cpu": True, "count": "1"}], [{"cpu": 0, "count": 0}],
                        [{"cpu": 0, "count": "00"}], [{"cpu": 0, "count": "18446744073709551616"}]):
            packet = deepcopy(base)
            packet["result"]["cpus"] = invalid
            with self.assertRaisesRegex(ValueError, "CPU count"):
                self.capture(packet)
