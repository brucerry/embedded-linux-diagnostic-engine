"""Read only the official registry index and amd64 manifest; no image pull."""
import hashlib
import http.client
import json
import re
from select_oci import DIGEST, MAX, select

HOST = "registry.access.redhat.com"
BASE = "/v2/ubi9/ubi/manifests/"
TAG = "9.8"
INDEX = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
IMAGE = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")

def fetch(ref, media):
    if ref != TAG and not re.fullmatch(DIGEST, ref):
        raise ValueError("invalid manifest reference")
    conn = http.client.HTTPSConnection(HOST, timeout=12)
    try:
        conn.request("GET", BASE+ref, headers={"Accept": ", ".join(media), "Accept-Encoding": "identity"})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(f"registry returned HTTP {res.status}")
        if res.getheader("Content-Type", "").split(";")[0].strip() not in media:
            raise ValueError("unexpected registry media type")
        digest = res.getheader("Docker-Content-Digest", "")
        if not re.fullmatch(DIGEST, digest):
            raise ValueError("no unambiguous registry digest")
        raw = res.read(MAX+1)
        if not 0 < len(raw) <= MAX or "sha256:"+hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("registry digest/body mismatch")
        if ref != TAG and digest != ref:
            raise ValueError("wrong requested digest")
        return raw, digest
    finally:
        conn.close()

def discover(get=fetch):
    index, digest = get(TAG, INDEX)
    doc = json.loads(index)
    entries = [e for e in doc.get("manifests", []) if e.get("platform", {}).get("architecture") == "amd64"
               and e.get("platform", {}).get("os") == "linux"]
    if len(entries) != 1 or not re.fullmatch(DIGEST, entries[0].get("digest", "")):
        raise ValueError("no unique amd64 manifest")
    child = entries[0]["digest"]
    manifest, _ = get(child, IMAGE)
    selected = select(index, digest, manifest)
    return {"registry":HOST, "discoveryTag":TAG, "indexDigest":digest,
            "image":HOST+"/ubi9/ubi@"+selected, "platform":"linux/amd64", "runtimeVerified":False}

if __name__ == "__main__":
    print(json.dumps(discover(), sort_keys=True))
