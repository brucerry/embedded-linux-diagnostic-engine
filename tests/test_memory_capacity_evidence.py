import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_memory_capacity_evidence import GAUGES, MAX_BYTES, verify


class MemoryCapacityEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.report = {"schema_version": 1, "kind": "memory_capacity",
                       "scope": "procfs_meminfo", "pressure": "not_assessed",
                       "fields": {key: {"status": "unavailable"} for key in GAUGES}}

    def encode(self):
        return json.dumps(self.report).encode("utf-8")

    def test_zero_is_observed_and_unavailable_is_not_zero(self):
        self.report["fields"]["swap_total_bytes"] = {"status": "observed", "value": "0"}
        raw = self.encode()
        result = verify(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["digest_selection"], "matched")
        self.assertEqual(result["fields"]["swap_total_bytes"]["value"], "0")
        self.assertNotIn("value", result["fields"]["zswap_physical_bytes"])
        self.assertFalse(result["device_sampled"])
        self.assertEqual(verify(raw)["digest_selection"], "unbound")

    def test_rejects_contract_scope_extra_keys_and_bad_gauges(self):
        base = copy.deepcopy(self.report)
        for member, value in (("schema_version", True), ("pressure", "healthy"), ("scope", "unknown")):
            with self.subTest(member=member):
                self.report = copy.deepcopy(base)
                self.report[member] = value
                with self.assertRaises(ValueError):
                    verify(self.encode())
        for field in ({"status": "unavailable", "value": "0"}, {"status": []},
                      {"status": "observed", "value": "1025"}, {"status": "observed", "value": "01"},
                      {"status": "observed", "value": "18446744073709551616"},
                      {"status": "observed", "value": 1024}):
            self.report = copy.deepcopy(base)
            self.report["fields"]["swap_free_bytes"] = field
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(self.encode())
        self.report = copy.deepcopy(base)
        del self.report["fields"]["swap_free_bytes"]
        with self.assertRaises(ValueError):
            verify(self.encode())

    def test_rejects_duplicates_overflow_buffer_and_wrong_digest(self):
        raw = self.encode()
        for report, digest in ((raw, "0" * 64), (raw, "invalid"),
                               (b'{"fields": {}, ' + raw[1:], None),
                               (b" " * (MAX_BYTES + 1), None)):
            with self.subTest(digest=digest, length=len(report)), self.assertRaises(ValueError):
                verify(report, digest)
