"""No-NIC QEMU serial driver; accept only one digest-bound lifecycle receipt."""
from hashlib import sha256
import json,os,re,selectors,signal,subprocess,sys,time
from pathlib import Path
IMAGE='2b1f0796ec31201b609643beca48de20d75f2879104a20adba327cbaf64b5f2b'
def verify(raw,pkg,payload):
    assert len(raw)<2**19
    lines=raw.replace(b'\r\n',b'\n').splitlines()
    phases=[x.split(b'=',1)[1] for x in lines if x.startswith(b'ENGINE_APK_PHASE=')]
    assert phases==[b'stock',b'installed',b'executed',b'removed']
    for mark in [b'ENGINE_APK_DONE=yes',b'ENGINE_APK_HASH='+pkg.encode(),b'ENGINE_PAYLOAD_HASH='+payload.encode(),b'ENGINE_CPU_BEGIN',b'ENGINE_CPU_END']:
        assert lines.count(mark)==1
    i,j=lines.index(b'ENGINE_CPU_BEGIN'),lines.index(b'ENGINE_CPU_END')
    assert i<j
    doc=b'\n'.join(lines[i+1:j])
    assert 0<len(doc)<=8192
    cpu=json.loads(doc)
    assert cpu['online']=={'status':'observed','cpus':[0]}
    assert cpu['process_affinity']=='not_assessed' and cpu['state_change']=='none'
    return dict(packageSHA=pkg,payloadSHA=payload,cpuReportSHA=sha256(doc).hexdigest(),
        guestImageSHA=IMAGE,installed=True,executed=True,removed=True,nic=False,
        physicalQualified=False,publicationAuthorized=False)
def main():
    image,initrd,initrd_sha,pkg,payload=sys.argv[1:]
    assert all(re.fullmatch('[a-f0-9]{64}',s) for s in (initrd_sha,pkg,payload))
    for name,h,limit in ((image,IMAGE,128*2**20),(initrd,initrd_sha,9*2**20)):
        f=Path(name);assert f.is_file() and not f.is_symlink() and 0<f.stat().st_size<=limit
        assert sha256(f.read_bytes()).hexdigest()==h
    args=["/usr/bin/qemu-system-aarch64","-machine","virt","-cpu","cortex-a57","-accel","tcg","-m","512","-smp","1","-nodefaults","-nic","none","-display","none","-serial","stdio","-monitor","none","-no-reboot","-kernel",image,"-initrd",initrd,"-append","console=ttyAMA0"]
    p=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
    sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ);deadline=time.monotonic()+100
    data=b'';opened=False;sent=False
    try:
        while time.monotonic()<deadline:
            if not sel.select(1):continue
            x=os.read(p.stdout.fileno(),4096)
            if not x:break
            data+=x;assert len(data)<2**19
            if not opened and b'Please press Enter to activate this console' in data:
                p.stdin.write(b'\n');p.stdin.flush();opened=True
            if not sent and re.search(rb'root@[^:\r\n]+:[^\r\n]*# ',data):
                p.stdin.write(b'/bin/sh /engine-apk-qa/lifecycle.sh\n');p.stdin.flush();sent=True
            if sent and any(l==b'ENGINE_APK_DONE=yes' or l.startswith(b'ENGINE_APK_FAIL=') for l in data.splitlines()):break
        assert sent
        issues=[l for l in data.splitlines() if re.fullmatch(rb'ENGINE_APK_FAIL=[a-z-]{1,30}',l)]
        if issues:
            print('::error title=OpenWrt APK guest failure phase::'+issues[-1].decode())
        result=verify(data,pkg,payload)
        assert p.poll() is None,'expected owned live guest until teardown'
    finally:
        sel.close()
        if p.poll() is None:
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=4)
        p.stdin.close();p.stdout.close()
    print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
