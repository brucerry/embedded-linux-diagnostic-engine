import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from check_block_stats_evidence import FIELDS
from check_block_window_evidence import verify


def view():
    return {"schema_version":1,"kind":"block_io_window","device":"sda","requested_wait_ms":250,
            "throughput_measured":False,"status":"observed",
            "continuity":"same_boot_diskseq_and_sysfs_inode","sample_start_interval_ms":250,
            "counters":{k:({"status":"gauge","before":"3","after":"0"} if k=="in_flight"
                           else {"status":"observed","delta":"18446744073709551615"})
                        for k in FIELDS[:11]}}


def run(j, device="sda", wait=250, digest=None):
    b=json.dumps(j).encode()
    return verify(b,device,wait,digest or hashlib.sha256(b).hexdigest())


class WindowEvidence(unittest.TestCase):
    def test_observed_and_explicit_missing_identity(self):
        out=run(view())
        self.assertEqual(out["reported_counter_fields"],11)
        self.assertFalse(out["device_identity_independently_verified"])
        v=view()
        for key in ("continuity","sample_start_interval_ms","counters"):
            v.pop(key)
        v.update(status="not_comparable",reason="diskseq_unavailable")
        self.assertEqual(run(v)["status"],"not_comparable")
        with self.assertRaisesRegex(ValueError,"unexpected measurements"):
            run(dict(v,counters={}))

    def test_exact_pins(self):
        for kwargs in ({"digest":"0"*64},{"wait":1},{"device":"sdb"}):
            with self.assertRaises(ValueError):
                run(view(),**kwargs)

    def test_reject_gauge_overflow_and_fake_reset_delta(self):
        for k,val in (
            ("in_flight",{"status":"observed","delta":"0"}),
            ("reads_completed",{"status":"observed","delta":"18446744073709551616"}),
            ("reads_completed",{"status":"observed","delta":1}),
            ("reads_completed",{"status":"decreased_or_reset","delta":"0"}),
        ):
            v=view(); v["counters"][k]=val
            with self.assertRaises(ValueError):
                run(v)

    def test_first_sample_identity_does_not_authenticate(self):
        v=view(); v["continuity"]="same_name"
        with self.assertRaisesRegex(ValueError,"invalid observed"):
            run(v)
        v=view(); v["sample_start_interval_ms"]=249
        with self.assertRaisesRegex(ValueError,"invalid observed"):
            run(v)

    def test_cli_refuses_bad_pin_without_stdout(self):
        tool = Path(__file__).resolve().parents[1] / "scripts" / "check_block_window_evidence.py"
        b = json.dumps(view()).encode()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "report.json"
            p.write_bytes(b)
            cmd = [sys.executable, "-B", str(tool), "--report", str(p), "--device", "sda",
                   "--sample-ms", "250", "--expected-sha256"]
            good = subprocess.run(cmd + [hashlib.sha256(b).hexdigest()],
                                  capture_output=True, text=True, timeout=5)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(json.loads(good.stdout)["status"], "observed")
            bad = subprocess.run(cmd + ["0" * 64], capture_output=True, text=True, timeout=5)
            self.assertEqual((bad.returncode, bad.stdout), (1, ""))
            self.assertIn("report differs", bad.stderr)
