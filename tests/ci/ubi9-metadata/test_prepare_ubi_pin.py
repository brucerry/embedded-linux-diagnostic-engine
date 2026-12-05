import hashlib
import json
import unittest
from unittest.mock import patch
import prepare_ubi_pin as m

def h(b):
    return "sha256:"+hashlib.sha256(b).hexdigest()

child = json.dumps({"schemaVersion":2,"config":{"digest":"sha256:"+"a"*64},"layers":[{}]}).encode()
entry = {"platform":{"os":"linux","architecture":"amd64"},"digest":h(child)}
def fake(entries=(entry,), image=child, index_digest=None):
    index = json.dumps({"schemaVersion":2,"manifests":entries}).encode()
    def get(ref, media):
        if ref == m.TAG:
            assert media == m.INDEX
            return index, index_digest or h(index)
        assert ref == h(child) and media == m.IMAGE
        return image, h(image)
    return get

class Cases(unittest.TestCase):
    def test_exact(self):
        result = m.discover(fake())
        self.assertEqual(result["image"],m.HOST+"/ubi9/ubi@"+h(child))
        self.assertIs(result["runtimeVerified"],False)
    def test_ambiguity(self):
        with self.assertRaisesRegex(ValueError,"unique"):
            m.discover(fake((entry,entry)))
    def test_bad_index_hash(self):
        with self.assertRaisesRegex(ValueError,"index-digest"):
            m.discover(fake(index_digest="sha256:"+"0"*64))
    def test_bad_image_hash(self):
        with self.assertRaisesRegex(ValueError,"image-digest"):
            m.discover(fake(image=child+b" "))
    def test_no_redirect(self):
        with patch.object(m.http.client,"HTTPSConnection") as cls:
            conn=cls.return_value
            conn.getresponse.return_value.status=302
            with self.assertRaisesRegex(ValueError,"HTTP 302"):
                m.fetch(m.TAG,m.INDEX)
            conn.request.assert_called_once()
            conn.close.assert_called_once()
    def test_reject_custom_ref(self):
        with patch.object(m.http.client,"HTTPSConnection") as cls:
            with self.assertRaisesRegex(ValueError,"reference"):
                m.fetch("latest",m.INDEX)
            cls.assert_not_called()

if __name__ == "__main__":
    unittest.main()
