"""Create only an allowlisted, digest-bound guest sidecar."""
import hashlib,re,runpy,sys
from pathlib import Path
# -I intentionally excludes the script directory; load only the checked-out sibling.
_ingress = runpy.run_path(str(Path(__file__).resolve().with_name("ingress.py")))
attr, encode = _ingress["attr"], _ingress["encode"]
def main():
    root,script,out,keyhash,pkgsha,idxsha,payload=sys.argv[1:]
    root=Path(root)
    expect={'repo/eld-engine-0.4.0-r1.apk':(pkgsha,8*2**20),'repo/packages.adb':(idxsha,2**20),'keys/fixture.pub.pem':(keyhash,4096)}
    assert all(re.fullmatch('[a-f0-9]{64}',x) for x in (keyhash,pkgsha,idxsha,payload))
    base='engine-apk-qa'
    rows=[(n,0o40700,b'') for n in (base,base+'/repo',base+'/keys')]
    for name,(digest,bound) in expect.items():
        raw=attr(root/name,bound)
        assert hashlib.sha256(raw).hexdigest()==digest
        rows.append((base+'/'+name,0o100400,raw))
    rows.extend([(base+'/identity',0o100400,(pkgsha+' '+idxsha+' '+payload+'\n').encode()),
        (base+'/repositories',0o100400,b'/engine-apk-qa/repo/packages.adb\n'),
        (base+'/lifecycle.sh',0o100500,attr(script,16384)),('TRAILER!!!',0,b'')])
    result=encode(rows)
    with open(out,'xb') as f:f.write(result)
    print(hashlib.sha256(result).hexdigest())
if __name__=='__main__':main()
