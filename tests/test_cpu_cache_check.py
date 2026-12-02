import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_cache import verify


def data(**fields):
    obs = lambda value: {"status": "observed", "value": value}
    result = dict(status="observed", cache_type=obs("Unified"), level=obs("3"),
                  capacity_bytes=obs("1048576"), line_bytes={"status": "unavailable"},
                  shared_cpus={"status": "observed", "cpus": [0, 8]})
    row = dict(schema_version=1, kind="linux_cpu_cache", scope="kernel_cache_labels_only",
               cpu=0, cache_index=3, sample_relation="separate_reads", state_change="none",
               performance="not_assessed", result=dict(result, **fields))
    raw = json.dumps(row).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class CacheCheck(unittest.TestCase):
    def test_digest_and_selected_entry(self):
        raw, pin = data()
        out = verify(raw, 0, 3, pin)
        self.assertEqual(out["result"]["capacity_bytes"]["value"], "1048576")
        self.assertEqual(out["result"]["line_bytes"], {"status": "unavailable"})
        self.assertFalse(out["host_sampled"])
        for cpu, index, sha in [(8, 3, pin), (0, 0, pin), (0, 3, "0"*64)]:
            with self.assertRaises(ValueError):
                verify(raw, cpu, index, sha)

    def test_invalid_fields_fail_closed(self):
        for name, row in [
            ("cache_type", {"status": "observed", "value": "bad"}),
            ("capacity_bytes", {"status": "observed", "value": "32"}),
            ("level", {"status": "observed", "value": True}),
            ("shared_cpus", {"status": "observed", "cpus": [8, 0]}),
        ]:
            raw, pin = data(**{name: row})
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(raw, 0, 3, pin)
