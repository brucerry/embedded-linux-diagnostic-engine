import os, re, selectors, signal, subprocess, sys, time
d, image, expected_sha, kernel = sys.argv[1:]
assert kernel in {"5.15.167", "6.6.144"}
assert re.fullmatch(r"[0-9a-f]{64}",expected_sha)
args=["/usr/bin/qemu-system-aarch64","-machine","virt","-cpu","cortex-a57","-accel","tcg","-m","512","-smp","2","-nodefaults","-nic","none","-display","none","-serial","stdio","-monitor","none","-no-reboot","-kernel",image,"-initrd",d+"/engine-inert-ingress.cpio","-append","console=ttyAMA0"]
p=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
s=selectors.DefaultSelector()
s.register(p.stdout,selectors.EVENT_READ)
deadline=time.monotonic()+75
activated=False
queried=False
data=b""
try:
    while time.monotonic()<deadline:
        if not s.select(min(1,max(0,deadline-time.monotonic()))):
            continue
        chunk=os.read(p.stdout.fileno(),4096)
        if not chunk:
            break
        data+=chunk
        if len(data)>1048576:
            raise RuntimeError("UART output limit")
        if b"Please press Enter to activate this console" in data and not activated:
            p.stdin.write(b"\n")
            p.stdin.flush()
            activated=True
        if re.search(rb"root@[^:\r\n]+:[^\r\n]*# ",data) and not queried:
            probe = "/bin/sh /engine-qa/guest-probe.sh"
            p.stdin.write((probe+"\n").encode("ascii"))
            p.stdin.flush()
            queried=True
        expected=[("GUEST_KERNEL="+kernel).encode("ascii"),b"GUEST_ARCH=aarch64",b"GUEST_ENGINE_HASH="+expected_sha.encode("ascii"),b"GUEST_PROBE_DONE=yes"]
        if all(v in data.splitlines() for v in expected):
            import hashlib, json
            normalized=data.replace(b"\r\n",b"\n")
            records=re.findall(rb"(?m)^GUEST_RECORD ([a-z-]+) ([0-9a-f]{64})\n([\s\S]*?)\nGUEST_RECORD_END \1$",normalized)
            names=["before","cpu-masks","pressure","pressure-series","after"]
            assert [r[0].decode() for r in records]==names
            for name,digest,report in records:
                assert 0<len(report)<131072 and hashlib.sha256(report).hexdigest().encode()==digest
                json.loads(report)
                open(d+"/"+name.decode()+".json","wb").write(report)
                print(name.decode()+" sha256="+digest.decode())
            break
    else:
        expected=[]
    if not queried or not expected or not all(v in data.splitlines() for v in expected):
        raise SystemExit("Guest probe not verified")
finally:
    open(d+"/engine-uart.log","wb").write(data)
    if p.poll() is None:
        os.killpg(p.pid,signal.SIGTERM)
        try:
            p.wait(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL)
            p.wait(timeout=4)
