"""Prepare and verify a runner-owned glibc compatibility sample."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from ubi_floor_preview import NAME, plan

IMAGE = "registry.access.redhat.com/ubi9/ubi@sha256:e43cb585942232ae19e9f351f01fa543038f289a4479ab4e3166eff7fc3ad0d8"
SOURCE = "59b8bab7c037822168bd8480ed3ff4e1c2c089ac"
TREE = "46390bf87dcc9bde921bfa8c63b735e77c593503"
LIMIT = 256*1024
CONTRACTS = 94

def argv(payload, digest, name):
    if not re.fullmatch(r"eld-floor-[a-z0-9]{12,40}", name):
        raise ValueError("expected one private container name")
    command = plan(IMAGE, payload, digest)["argv"]
    command[3:3] = ["--name",name]
    command[-1] = 'v="$(getconf GNU_LIBC_VERSION)"; test "$v" = "glibc 2.34"; printf "%s\\n" "$v"; /eld-engine --help >/dev/null; /eld-engine capabilities'
    return command

def receipt(output,digest):
    if not re.fullmatch(r"[a-f0-9]{64}",digest):
        raise ValueError("payload digest")
    if not 0 < len(output) <= LIMIT:
        raise ValueError("output outside budget")
    first,sep,raw=output.partition(b"\n")
    if not sep or first!=b"glibc 2.34":
        raise ValueError("runtime glibc not verified")
    data=json.loads(raw)
    capabilities=data.get("contracts") if type(data) is dict else None
    if type(capabilities) is not dict or len(capabilities)!=CONTRACTS:
        raise ValueError("candidate capability count changed")
    if (data.get("architecture")!="x86_64" or data.get("os_target")!="linux" or
        type(data.get("capabilities_schema_version")) is not int or data["capabilities_schema_version"]!=1):
        raise ValueError("candidate platform or schema mismatch")
    if data.get("hardware_availability")!="not_checked":
        raise ValueError("bare capabilities must not claim device observation")
    return {"kind":"engine-glibc-floor-smoke","source":SOURCE,"tree":TREE,"image":IMAGE,
            "payloadSha":digest,"runtimeGlibc":"2.34","contracts":CONTRACTS,"hardwareChecked":False,
            "releaseAcceptance":False}

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("payload",type=Path)
    cli.add_argument("digest")
    cli.add_argument("name")
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    command=argv(args.payload,args.digest,args.name)
    with args.output.open("xb") as f:
        subprocess.run(command,check=True,timeout=25,stdout=f)
    with args.output.open("rb") as f:
        sample=f.read(LIMIT+1)
    with args.payload.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=args.digest:
            raise ValueError("payload changed")
    print(json.dumps(receipt(sample,args.digest),sort_keys=True))

if __name__ == "__main__":
    main()
