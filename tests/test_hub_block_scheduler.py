import hashlib
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import plan_hub_block_scheduler as m
F=ROOT/'tests/fixtures/block-scheduler'
CAP=(F/'caps.json').read_bytes()
sha=lambda b:hashlib.sha256(b).hexdigest()
def verify(b,device,digest=None):
    return m.verify(CAP,sha(CAP),dict(id='block-scheduler',device=device),b,digest or sha(b))
class SchedulerEvidence(unittest.TestCase):
    def test_authentic_reports(self):
        for name,device,state in [('native.json','loop0','observed'),('arm.json','test0','observed'),('native-absent.json','absent_eld_0','unavailable')]:
            r=verify((F/name).read_bytes(),device)
            self.assertEqual(r['evidence']['status'],state)
            self.assertFalse(r['canExecute'])
    def test_bare_none_has_no_invented_list(self):
        data=json.loads((F/'native.json').read_bytes())
        data['result']=dict(status='observed',form='none_only',active='none',listed=None)
        self.assertEqual(verify(json.dumps(data).encode(),'loop0')['evidence'],data['result'])
    def test_rejects_ambiguous_and_wrong_identity(self):
        data=json.loads((F/'native.json').read_bytes())
        for result in [
            dict(status='observed',form='none_only',active='none',listed=['none']),
            dict(status='observed',form='bracketed_list',active='none',listed=['mq-deadline']),
            dict(status='observed',form='bracketed_list',active='none',listed=['none','none']),
            dict(status='unavailable',active='none'),
        ]:
            with self.subTest(result=result),self.assertRaises(ValueError):
                verify(json.dumps(data|dict(result=result)).encode(),'loop0')
        b=(F/'native.json').read_bytes()
        with self.assertRaises(ValueError):verify(b,'test0')
        with self.assertRaises(ValueError):verify(b,'loop0','0'*64)
