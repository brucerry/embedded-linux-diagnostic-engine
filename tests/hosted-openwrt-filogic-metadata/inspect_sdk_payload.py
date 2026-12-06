"""Read-only linked ELF fingerprint for actual native SDK package receipts."""
import json,pathlib,re,subprocess,sys,tempfile
from inspect_ipk import members, read_private, receipt
def check_elf(payload):
    with tempfile.TemporaryDirectory() as tmp:
        f=pathlib.Path(tmp)/'never-executed'
        f.write_bytes(payload)
        reply=subprocess.run(['readelf','-W','-h','-l','-d',str(f)],check=True,
            capture_output=True,text=True,timeout=8).stdout
    assert re.search(r'^\s*Machine:\s*AArch64\s*$',reply,re.M)
    interpret=re.findall(r'Requesting program interpreter: ([^\]\r\n]+)\]',reply)
    assert interpret==['/lib/ld-musl-aarch64.so.1'],'Expected SDK dynamic musl interpreter'
    libs=sorted(re.findall(r'\(NEEDED\).*?\[([^\]\r\n]+)\]',reply))
    assert libs==['libc.so','libgcc_s.so.1'],'SDK direct library requirement changed'
    return dict(elfAbiVerified=True,elfArchitecture='aarch64',interpreter=interpret[0],needed=libs)
def main(file,digest,output=None):
    r=receipt(file,digest,"0.4.0-r1","aarch64_cortex-a53")
    raw=read_private(file)
    from inspect_ipk import HASH, OUTER
    assert HASH(raw)==digest
    items=members(raw,OUTER,set())
    payload=members(items['data.tar.gz'][0],{'usr/bin/eld-engine'},{'','usr','usr/bin'})['usr/bin/eld-engine'][0]
    assert HASH(payload)==r['packagePayloadSHA']
    r.update(check_elf(payload))
    if output is not None:
        with output.open('xb') as out:out.write(payload)
    print(json.dumps(r,sort_keys=True))
if __name__=='__main__':
    assert len(sys.argv) in {3,4}
    main(pathlib.Path(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3]) if len(sys.argv)==4 else None)
