import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "plan_hub_block_discard.py"
FIXTURE = ROOT / "tests" / "fixtures" / "block-discard"
PIN = json.loads((FIXTURE / "fixture-manifest.json").read_text())["fixtures"]
SAMPLE = FIXTURE / "test0.json"
MISSING = FIXTURE / "missing0.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(device, *extra, cap_sha=PIN["caps.json"]):
    return subprocess.run([sys.executable,"-B",str(SCRIPT),"--device",device,
                           "--capabilities",str(FIXTURE/"caps.json"),"--capabilities-sha256",cap_sha,*extra],
                          capture_output=True,timeout=4,check=False)


def pair(path, digest_value=None):
    return ("--report",str(path),"--report-sha256",digest_value or PIN[path.name])


class TestDiscardEvidence(unittest.TestCase):
    def accept(self, outcome):
        self.assertEqual(outcome.returncode,0,outcome.stderr)
        data=json.loads(outcome.stdout)
        self.assertIs(data["canExecute"],False)
        self.assertIs(data["hostSampled"],False)
        self.assertIs(data["discardIssued"],False)
        return data

    def refused(self,outcome):
        self.assertNotEqual(outcome.returncode,0)
        self.assertEqual(outcome.stdout,b"")

    def test_preview_and_fixture_hashes(self):
        for name,wanted in PIN.items():
            self.assertEqual(digest((FIXTURE/name).read_bytes()),wanted)
        data=self.accept(run("test0"))
        self.assertEqual(data["argvPreview"],["storage","block-discard-limits","--device","test0"])
        self.assertNotIn("evidence",data)

    def test_exact_zero_max_and_missing(self):
        data=self.accept(run("test0",*pair(SAMPLE)))["evidence"]
        self.assertEqual(data["granularity"],{"status":"unavailable"})
        self.assertEqual(data["configured_limit"],{"status":"observed","value_bytes":"0"})
        self.assertEqual(data["hardware_limit"],{"status":"observed","value_bytes":"18446744073709551615"})
        self.assertEqual(self.accept(run("missing0",*pair(MISSING)))["evidence"],{"status":"unavailable"})

    def test_reject_unsafe_scope_and_digests(self):
        for dev in ("../test0","test0/queue","-test0","é0","x"*33):
            self.refused(run(dev))
        self.refused(run("test0","--execute"))
        self.refused(run("test0","--report",str(SAMPLE)))
        self.refused(run("test0",cap_sha="0"*64))
        self.refused(run("missing0",*pair(SAMPLE)))
        self.refused(run("test0",*pair(SAMPLE,"0"*64)))

    def test_reject_invalid_limit_even_with_matching_digest(self):
        original=json.loads(SAMPLE.read_bytes())
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"modified.json"
            for val in (0,False,"00","18446744073709551616","-1","+1","０"):
                with self.subTest(val=val):
                    original["result"]["configured_limit"]["value_bytes"]=val
                    b=json.dumps(original).encode()
                    path.write_bytes(b)
                    self.refused(run("test0",*pair(path,digest(b))))
            path.unlink()
            path.symlink_to(SAMPLE)
            self.refused(run("test0",*pair(path,PIN[SAMPLE.name])))
