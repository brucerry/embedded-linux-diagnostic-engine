import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_i2c_adapter_evidence import verify


def data(**patch):
    return json.dumps({"schema_version": 1, "kind": "i2c_adapter_label",
                       "bus": 0, "scope": "logical_adapter_metadata_only",
                       "status": "observed", "name": {"status": "unavailable"},
                       **patch}).encode()


class AdapterEvidence(unittest.TestCase):
    def test_registered_with_missing_label_is_not_a_missing_adapter(self):
        raw = data()
        r = verify(raw, 0, hashlib.sha256(raw).hexdigest())
        self.assertEqual(r["status"], "observed")
        self.assertEqual(r["name"]["status"], "unavailable")
        self.assertFalse(r["bus_probed"])

    def test_scope_bus_digest_and_label_are_checked(self):
        for raw in (data(bus=1), data(status="changed"), data(bus=False),
                    data(name={"status": "observed", "value": "fake\nextra"}),
                    data(name={"status": "unavailable", "value": "inconsistent"}),
                    data(scope="scan"), b'{"bus":0,"bus":1}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                verify(raw, 0, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            verify(data(), 0, "0" * 64)
