"""Offline identity admission for an independently obtained official OCI index."""
import hashlib,json,re
MAX=2**21
DIGEST=r"sha256:[a-f0-9]{64}"
def select(index, expected_digest, image):
    if (not 0<len(index)<=MAX or not re.fullmatch(DIGEST,expected_digest) or
        "sha256:"+hashlib.sha256(index).hexdigest()!=expected_digest):
        raise ValueError("manifest-index-digest")
    j=json.loads(index)
    if j.get("schemaVersion")!=2 or not isinstance(j.get("manifests"),list):
        raise ValueError("manifest-index-format")
    entries=[r for r in j["manifests"] if r.get("platform",{}).get("architecture")=="amd64" and
             r.get("platform",{}).get("os")=="linux"]
    if len(entries)!=1 or not re.fullmatch(DIGEST,entries[0].get("digest","")):
        raise ValueError("manifest-platform")
    digest=entries[0]["digest"]
    if not 0<len(image)<=MAX or "sha256:"+hashlib.sha256(image).hexdigest()!=digest:
        raise ValueError("manifest-image-digest")
    manifest=json.loads(image)
    if manifest.get("schemaVersion")!=2 or not manifest.get("layers") or not re.fullmatch(DIGEST,manifest.get("config",{}).get("digest","")):
        raise ValueError("manifest-image-format")
    return digest
