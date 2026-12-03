import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import plan_hub_block_queue_policy as v

F=ROOT/'tests'/'fixtures'/'block-queue-policy'
CAP=(F/'caps.json').read_bytes()
NATIVE=(F/'native.json').read_bytes()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def verify(raw, disk='loop0'):
    if isinstance(raw,dict):
        raw=json.dumps(raw).encode()
    return v.verify(CAP,sha(CAP),disk,raw,sha(raw))

class TestSavedPolicy(unittest.TestCase):
    def test_actual_and_absent_packets(self):
        self.assertFalse(verify(NATIVE)['canExecute'])
        self.assertEqual(verify(NATIVE)['evidence'],json.loads(NATIVE)['result'])
        self.assertEqual(verify((F/'absent.json').read_bytes(),'absent_eld_0')['evidence'],
                         {'status':'unavailable'})

    def test_observed_zero_none_and_unavailable_are_distinct(self):
        x=json.loads(NATIVE)
        x['result']['read_ahead']={'status':'observed','unit':'bytes','value':'0'}
        x['result']['request_allocation_limit']={'status':'unavailable'}
        x['result']['completion_affinity']={'status':'observed','unit':'policy','value':'none'}
        self.assertEqual(verify(x)['evidence'],x['result'])

    def test_refuses_unbound_or_contradictory(self):
        for key,row in [
            ('read_ahead',{'status':'observed','unit':'bytes','value':'1'}),
            ('read_ahead',{'status':'observed','unit':'bytes','value':'18446744073709551616'}),
            ('request_allocation_limit',{'status':'observed','unit':'bytes','value':'128'}),
            ('completion_affinity',{'status':'observed','unit':'policy','value':'any_cpu'}),
            ('completion_affinity',{'status':'unavailable','value':'none'}),
        ]:
            x=json.loads(NATIVE); x['result'][key]=row
            with self.subTest(key=key,row=row),self.assertRaises(ValueError):
                verify(x)
        with self.assertRaises(ValueError):
            verify(NATIVE,'test0')
        with self.assertRaises(ValueError):
            v.verify(CAP,sha(CAP),'loop0',NATIVE,'0'*64)
        with self.assertRaises(ValueError):
            v.verify(CAP,'0'*64,'loop0',NATIVE,sha(NATIVE))
        with self.assertRaises(ValueError):
            verify(NATIVE.replace(b'"scope":',b'"scope":null,"scope":',1))
