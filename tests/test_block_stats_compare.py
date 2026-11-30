import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from check_block_stats_evidence import FIELDS
from compare_block_stats_evidence import compare


def sample(t, n="0", gauge="0", count=11, **override):
    d = dict(schema_version=1, kind="block_io_counters", device="sda",
             scope="block_layer_counters_only", status="observed", field_count=count,
             counters=dict.fromkeys(FIELDS[:count], "0"), throughput_measured=False)
    d["counters"].update(reads_completed=n, in_flight=gauge)
    doc = json.dumps(d).encode()
    h = hashlib.sha256(doc).hexdigest()
    r = dict(schema=1,device="sda",target="a"*64, boot_id="26c867cc-0f6c-4119-bcb0-a185b7ee9806",
             attachment="b"*64,boottime_ns=str(t),report_sha256=h)
    r.update(override)
    capture = json.dumps(r).encode()
    return doc, h, capture, hashlib.sha256(capture).hexdigest()


class Comparison(unittest.TestCase):
    def test_exact_integer_gauge_and_optional_layout(self):
        a = sample(1,"9007199254740992","3")
        b = sample(2,"9007199254740993","0",count=15)
        v = compare(a,b,"sda")
        self.assertEqual(v["counters"]["reads_completed"]["delta"], "1")
        self.assertEqual(v["counters"]["in_flight"], {"status":"gauge","before":"3","after":"0"})
        self.assertEqual(v["counters"]["discards_completed"]["reason"], "field_missing")
        self.assertNotIn("flush_ms",v["counters"])
        self.assertFalse(v["throughput_measured"])
    def test_decrease_is_not_a_delta(self):
        v = compare(sample(1,"5"), sample(2,"2"), "sda")
        self.assertEqual(v["counters"]["reads_completed"], {"status":"decreased_or_reset"})
    def test_refuses_unmatched_or_reversed_receipts(self):
        for b in (sample(2,attachment="c"*64), sample(2,target="e"*64),
                  sample(2,boot_id="112266cc-0f6c-4119-bcb0-a185b7ee9806")):
            with self.assertRaisesRegex(ValueError,"target, boot, or attachment"):
                compare(sample(1),b,"sda")
        with self.assertRaisesRegex(ValueError,"time must increase"):
            compare(sample(2),sample(1),"sda")
    def test_receipt_must_bind_selected_report(self):
        with self.assertRaisesRegex(ValueError,"does not bind"):
            compare(sample(1),sample(2,report_sha256="c"*64),"sda")

    def test_cli_refuses_bad_digest_and_oversize_without_stdout(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "compare_block_stats_evidence.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = [sys.executable, "-B", str(script), "--device", "sda"]
            for label, item in (("before", sample(1)), ("after", sample(2,"1"))):
                a, b = root / (label+".json"), root / (label+"-receipt.json")
                a.write_bytes(item[0]); b.write_bytes(item[2])
                args.extend(["--"+label,str(a),item[1],str(b),item[3]])
            run = lambda a: subprocess.run(a,capture_output=True,text=True,timeout=5)
            good = run(args)
            self.assertEqual(good.returncode,0,good.stderr)
            self.assertEqual(json.loads(good.stdout)["counters"]["reads_completed"]["delta"],"1")
            bad = run(args[:-1]+["0"*64])
            self.assertEqual((bad.returncode,bad.stdout),(1,""))
            self.assertIn("receipt differs",bad.stderr)
            b.write_bytes(b"x"*4097)
            large = run(args)
            self.assertEqual((large.returncode,large.stdout),(1,""))
            self.assertIn("bounded",large.stderr)
