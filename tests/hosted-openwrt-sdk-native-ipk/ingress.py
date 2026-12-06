"""Build one cell-owned guest ingress, without executing or extracting the IPK."""
import hashlib, os, re, stat, sys
from pathlib import Path
def attr(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        s=os.fstat(f.fileno());assert stat.S_ISREG(s.st_mode) and 0<s.st_size<=limit
        assert s.st_uid==os.getuid() and not (s.st_mode&0o022)
        data=f.read(limit+1);assert len(data)==s.st_size
        return data
def encode(records):
    buf=bytearray()
    for i,(name,mode,data) in enumerate(records,1):
        n=name.encode("ascii")+b"\0"
        buf.extend(b"070701"+b"".join(f"{x:08x}".encode("ascii") for x in [i,mode,0,0,1,0,len(data),0,0,0,0,len(n),0]))
        buf.extend(n);buf.extend(b"\0"*((-len(buf))%4))
        buf.extend(data);buf.extend(b"\0"*((-len(buf))%4))
    return bytes(buf)
def main():
    pkg,script,h,payload,out=sys.argv[1:];p=Path(pkg)
    assert p.name=='eld-engine_0.4.0-r1_aarch64_generic.ipk'
    assert all(re.fullmatch('[a-f0-9]{64}',x) for x in (h,payload))
    raw=attr(p,8*2**20);assert hashlib.sha256(raw).hexdigest()==h
    base='engine-ipk-qa'
    data=encode([(base,0o40700,b''),(base+'/'+p.name,0o100400,raw),
        (base+'/identity',0o100400,(h+' '+payload+'\n').encode()),
        (base+'/lifecycle.sh',0o100500,attr(script,16_384)),('TRAILER!!!',0,b'')])
    with open(out,'xb') as f:f.write(data)
    print(hashlib.sha256(data).hexdigest())
if __name__=='__main__':main()
