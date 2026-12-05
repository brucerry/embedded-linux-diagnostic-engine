"""Plan an isolated GLIBC floor smoke; this module never invokes a runtime."""
import hashlib
import re
from pathlib import Path

NAME = "eld-engine-linux-x86_64-gnu"
PREFIX = "registry.access.redhat.com/ubi9/ubi@sha256:"

def hash_stream(file, block=65536):
    result = hashlib.sha256()
    for chunk in iter(lambda: file.read(block), b""):
        result.update(chunk)
    return result.hexdigest()


def plan(image, payload, expected_sha):
    if not re.fullmatch(re.escape(PREFIX)+r"[0-9a-f]{64}", image):
        raise ValueError("expected official pinned userspace")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        raise ValueError("expected selected payload digest")
    p=Path(payload)
    if not p.is_absolute() or p.resolve(strict=True)!=p or p.name!=NAME or not p.is_file():
        raise ValueError("expected a concrete isolated payload path")
    if not (0<p.stat().st_size<=33554432) or ":" in str(p) or "," in str(p):
        raise ValueError("payload path or size")
    with p.open("rb") as f:
        if hash_stream(f)!=expected_sha:
            raise ValueError("payload mismatch")
    return {"execution":"none","runtimeVerified":False,"image":image,"payloadSha":expected_sha,
            "argv":["docker","run","--rm","--pull=never","--network=none","--read-only",
                    "--cap-drop=ALL","--security-opt=no-new-privileges","--user=65534:65534",
                    "--platform=linux/amd64","--memory=256m","--pids-limit=64",
                    "--mount",f"type=bind,src={p},dst=/eld-engine,readonly",image,
                    "/bin/sh","-ec",'test "$(getconf GNU_LIBC_VERSION)" = "glibc 2.34"; /eld-engine --help >/dev/null; /eld-engine capabilities']}
