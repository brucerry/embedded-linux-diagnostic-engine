"""Read a bounded bare-capabilities result, never grant physical device credit."""
import argparse,hashlib,json,re
from pathlib import Path
SOURCE="59b8bab7c037822168bd8480ed3ff4e1c2c089ac"
TREE="46390bf87dcc9bde921bfa8c63b735e77c593503"

def value(raw,sha,source,tree):
    if not(re.fullmatch(r"[a-f0-9]{64}",sha) and source==SOURCE and tree==TREE and 0<len(raw)<=262144):
        raise ValueError("candidate-identity")
    j=json.loads(raw)
    if (type(j) is not dict or j.get("architecture")!="aarch64" or j.get("os_target")!="linux" or
        j.get("hardware_availability")!="not_checked" or type(j.get("capabilities_schema_version")) is not int
        or j["capabilities_schema_version"]!=1 or type(j.get("contracts")) is not dict or len(j["contracts"])!=94):
        raise ValueError("unexpected-capabilities")
    return {"kind":"arm64-native-linux-vm-smoke","source":SOURCE,"tree":TREE,"payloadSHA256":sha,
            "contracts":94,"physicalHardware":False,"openwrtQualified":False,"releaseAcceptance":False}

def main():
    p=argparse.ArgumentParser()
    for k in ("binary","sample"):p.add_argument(k,type=Path)
    p.add_argument("source");p.add_argument("tree")
    a=p.parse_args()
    digest=hashlib.sha256()
    if (a.binary.is_symlink() or not a.binary.is_file() or not 0<a.binary.stat().st_size<=32*1024*1024
        or a.sample.is_symlink() or not a.sample.is_file()):
        raise ValueError("not-private-regular-input")
    with a.binary.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):digest.update(chunk)
    with a.sample.open("rb") as f:raw=f.read(262145)
    print(json.dumps(value(raw,digest.hexdigest(),a.source,a.tree),sort_keys=True))
if __name__=="__main__":
    main()
