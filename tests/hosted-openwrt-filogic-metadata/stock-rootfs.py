"""Inspect only verified stock FIT data; never boot, mount, install, or run the image."""
import hashlib,json,re,struct,subprocess,sys
from pathlib import Path
IMAGE="openwrt-24.10.8-mediatek-filogic-bananapi_bpi-r3-squashfs-sysupgrade.itb"
SHA="2831f0e803eb9ec27a9faa0653c23bff6a96ab872cbdac919cf5aeb9845cb3fe"
CFG="config-mt7986a-bananapi-bpi-r3"
BASE={"libc":None,"libgcc1":None}
def run(args,limit=65536):
    p=subprocess.run(args,check=True,capture_output=True,timeout=10)
    if len(p.stdout)>limit:raise ValueError("tool-output-limit")
    return p.stdout
def digest(b):return hashlib.sha256(b).hexdigest()
def fit(image,raw):
    magic,size=struct.unpack(">II",raw[:8]);assert magic==0xd00dfeed and 40<=size<=2**20
    def get(node,key,kind="s"):
        return run(["/usr/bin/fdtget","-t",kind,str(image),node,key],8192).decode().strip()
    def ls(node):
        return run(["/usr/bin/fdtget","-l",str(image),node],8192).decode().split()
    def props(node):
        return run(["/usr/bin/fdtget","-p",str(image),node],8192).decode().split()
    assert get("/configurations","default")==CFG
    assert CFG in ls("/configurations")
    loads=get("/configurations/"+CFG,"loadables").split()
    ns=ls("/images")
    assert 2<=len(ns)<=40 and len(ns)==len(set(ns)) and 1<=len(loads)<=8 and len(loads)==len(set(loads))
    assert set(loads).issubset(ns)
    xs=[];fs=[]
    for name in ns:
        assert re.fullmatch("[a-zA-Z0-9._@-]{1,70}",name)
        p="/images/"+name;k=get(p,"type")
        fields=set(props(p));pos=None
        if "data-position" in fields:
            assert "data-offset" not in fields and "data" not in fields
            pos=int(get(p,"data-position","x"),16); length=int(get(p,"data-size","x"),16)
            assert size<=pos<len(raw) and 0<length<=len(raw)-pos
            xs.append((pos,pos+length))
        if k=="filesystem":
            assert name in loads and pos is not None and 4096<=length<=24*2**20
            assert get(p,"arch")=="arm64" and get(p,"compression")=="none"
            hashes=[p+"/"+h for h in ls(p) if get(p+"/"+h,"algo")=="sha1"]
            assert len(hashes)==1
            code=get(hashes[0],"value","bx").split()
            assert len(code)==20 and all(re.fullmatch("[a-fA-F0-9]{1,2}",x) for x in code)
            h=bytes(int(x,16) for x in code).hex()
            part=raw[pos:pos+length]
            assert part[:4]==b"hsqs" and hashlib.sha1(part).hexdigest()==h
            fs.append(part)
    xs.sort()
    assert all(a[1]<=b[0] for a,b in zip(xs,xs[1:]))
    assert len(fs)==1
    return fs[0]
def package_versions(raw):
    assert len(raw)<524288
    rows={}
    for item in re.split(r"\n\s*\n",raw.decode()):
        fields={}
        for line in item.splitlines():
            if line.startswith((" ","\t")):continue
            k,sep,v=line.partition(": ")
            if sep and k in {"Package","Status","Version"}:
                assert k not in fields
                fields[k]=v
        name=fields.get("Package")
        if name not in BASE:continue
        assert name not in rows
        status=fields["Status"].split()
        assert len(status)==3 and status[0]=="install" and status[2]=="installed"
        value=fields["Version"]
        assert re.fullmatch(r"[a-zA-Z0-9.+_~-]{1,80}",value)
        rows[name]=value
    assert rows.keys()==BASE.keys()
    return rows
def main(work):
    image=work/IMAGE
    raw=image.read_bytes(); assert 2**20<=len(raw)<=32*2**20 and digest(raw)==SHA
    root=fit(image,raw); sq=work/"rootfs.sqfs"
    with sq.open("xb") as f:f.write(root)
    cat=lambda name,n:run(["/usr/bin/unsquashfs","-cat",str(sq),name],n)
    versions=package_versions(cat("usr/lib/opkg/status",524288))
    libc=cat("lib/libc.so",8*2**20); libgcc=cat("lib/libgcc_s.so.1",4*2**20)
    for name,blob in [("libc.elf",libc),("libgcc.elf",libgcc)]:
        assert blob[:4]==b"\x7fELF" and blob[4:7]==b"\x02\x01\x01" and blob[18:20]==b"\xb7\x00"
        with (work/name).open("xb") as f:f.write(blob)
    listing=run(["/usr/bin/unsquashfs","-lln","-no-progress",str(sq),"lib/ld-musl-aarch64.so.1"]).decode()
    lines=[l for l in listing.splitlines() if "/lib/ld-musl-aarch64.so.1" in l]
    assert len(lines)==1
    if lines[0].startswith("l"):
        assert lines[0].rsplit(" -> ",1)[-1] in {"libc.so","/lib/libc.so"}
    else:
        assert lines[0].startswith("-") and cat("lib/ld-musl-aarch64.so.1",8*2**20)==libc
    print("::notice title=Stock Filogic BPI-R3 runtime dependencies::"+json.dumps(dict(imageSHA=SHA,rootfsSHA=digest(root),target="mediatek/filogic",board="bananapi_bpi-r3",configuration=CFG,libcSHA=digest(libc),libgccSHA=digest(libgcc),versions=versions,arch="aarch64",loaderVerified=True,readOnly=True,booted=False,installationVerified=False,physicalQualified=False,publicationAuthorized=False),sort_keys=True))
if __name__=="__main__":main(Path(sys.argv[1]))
