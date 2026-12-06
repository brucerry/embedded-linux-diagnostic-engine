import hashlib,json,re,subprocess,sys
from pathlib import Path

def field(rows,name,indent):
    prefix=' '*indent+name+': '
    values=[x[len(prefix):] for x in rows if x.startswith(prefix)]
    if len(values)!=1:
        raise ValueError('metadata field missing/ambiguous')
    return values[0]

def inspect(text,digest,size):
    rows=text.splitlines()
    if not rows or rows[0]!='#%SCHEMA: 676B6370' or len(rows)>1500:
        raise ValueError('unexpected APK schema')
    start=rows.index('info:')
    end=next(i for i,x in enumerate(rows) if x.startswith('paths:'))
    vals=[field(rows[start+1:end],k,2) for k in ('name','version','arch')]
    if vals!=['eld-engine','0.4.0-r1','aarch64_generic']:
        raise ValueError('unexpected APK identity')
    candidates=[i for i,x in enumerate(rows[end:],end) if x=='      - name: eld-engine']
    if len(candidates)!=1:
        raise ValueError('ambiguous binary entry')
    i=candidates[0]
    parents=[x for x in rows[end:i] if x.startswith('  - ')]
    if not parents or parents[-1]!='  - name: usr/bin':
        raise ValueError('unexpected payload path')
    stop=next((j for j,x in enumerate(rows[i+1:],i+1) if not x.startswith('        ')),len(rows))
    item=rows[i+1:stop]
    if [field(item,'hash',8),field(item,'size',8),field(item,'mode',10)]!=[digest,str(size),'0755']:
        raise ValueError('payload does not match staged bytes')
    return dict(zip(('package','version','architecture'),vals),payloadSHA=digest)

def main(raw,binary,pkg_hash):
    dump,elf=Path(raw),Path(binary)
    if not re.fullmatch(r'[0-9a-f]{64}',pkg_hash) or not 0<dump.stat().st_size<=262144 or not 0<elf.stat().st_size<=12582912:
        raise ValueError('invalid metadata input limits')
    rec=inspect(dump.read_text(),hashlib.sha256(elf.read_bytes()).hexdigest(),elf.stat().st_size)
    r=subprocess.check_output(['readelf','-h','-l','-d',str(elf)],text=True,timeout=10)
    if not re.search(r'Machine:\s*AArch64',r):
        raise ValueError('wrong architecture')
    if re.findall(r'Requesting program interpreter: ([^\]]+)\]',r)!=['/lib/ld-musl-aarch64.so.1']:
        raise ValueError('wrong interpreter')
    if sorted(re.findall(r'Shared library: \[([^\]]+)\]',r))!=['libc.so','libgcc_s.so.1']:
        raise ValueError('wrong dependency closure')
    print(json.dumps(dict(rec,packageSHA=pkg_hash,elfAbiVerified=True,metadataMatchesStaged=True,installed=False,physicalQualified=False,publicationAuthorized=False)))
if __name__=='__main__':
    main(*sys.argv[1:])
