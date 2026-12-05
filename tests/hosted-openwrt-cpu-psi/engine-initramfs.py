from hashlib import sha256
from pathlib import Path
import sys
p=Path(sys.argv[1]); out=Path(sys.argv[2])
raw=p.read_bytes()
assert sha256(raw).hexdigest()==sys.argv[4]
buf=bytearray()
def member(i, name, mode, data=b''):
    n=name.encode("ascii")+b"\0"
    buf.extend(b"070701"+b"".join(f"{x:08x}".encode("ascii") for x in [i,mode,0,0,1,0,len(data),0,0,0,0,len(n),0]))
    buf.extend(n); buf.extend(b"\0"*((-len(buf))%4))
    buf.extend(data); buf.extend(b"\0"*((-len(buf))%4))
member(1,"engine-qa",0o40700)
member(2,"engine-qa/eld-engine",0o100500,raw)
member(3,"engine-qa/guest-probe.sh",0o100500,Path(sys.argv[3]).read_bytes())
member(0,"TRAILER!!!",0)
out.write_bytes(buf)
print(sha256(buf).hexdigest())
