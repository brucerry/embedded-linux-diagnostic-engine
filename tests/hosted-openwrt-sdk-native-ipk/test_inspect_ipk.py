import gzip, io, pathlib, tarfile, tempfile, unittest
from inspect_ipk import HASH, receipt

def bag(spec):
    b=io.BytesIO()
    with tarfile.open(fileobj=b,mode="w",format=tarfile.GNU_FORMAT) as t:
        for name,data,mode in spec:
            info=tarfile.TarInfo(name);info.mode=mode
            if data is None:
                info.type=tarfile.DIRTYPE;t.addfile(info)
            elif isinstance(data,str):
                info.type=tarfile.SYMTYPE;info.linkname=data;t.addfile(info)
            else:
                info.size=len(data);t.addfile(info,io.BytesIO(data))
    return gzip.compress(b.getvalue(),mtime=0)
payload=b"\x7fELF synthetic stub, never executable"
good=("./usr/bin/eld-engine",payload,0o755)
meta=b"Package: eld-engine\nVersion: 0.4.0-r1\nArchitecture: aarch64_generic\nDepends: libc, libgcc\nDescription: fixture"
def pkg(entries=(good,), control=meta):
    return bag([("./debian-binary",b"2.0\n",0o644),
        ("./control.tar.gz",bag([(".",None,0o755),("./control",control,0o644)]),0o644),
        ("./data.tar.gz",bag([(".",None,0o755),("./usr",None,0o755),("./usr/bin",None,0o755),*entries]),0o644)])

class Check(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.file=pathlib.Path(self.dir.name)/"fixture.ipk"
    def tearDown(self):self.dir.cleanup()
    def inspect(self, raw, sha=None, version="0.4.0-r1"):
        self.file.write_bytes(raw)
        return receipt(self.file,sha or HASH(raw),version,"aarch64_generic")
    def test_exact_payload_not_release(self):
        x=self.inspect(pkg())
        self.assertEqual(x["packagePayloadSHA"],HASH(payload))
        for field in ("executed","unpacked","elfAbiVerified","runtimeQualified","publicationAuthorized"):
            self.assertFalse(x[field])
    def test_rejections(self):
        controls=[
            (pkg(),{"sha":"0"*64}),
            (pkg(),{"version":"0.5.0-1"}),
            (pkg(control=meta+b"\nVersion: 0.4.0-r1"),{}),
            (pkg(control=meta.replace(b"aarch64_generic",b"x86_64")),{}),
            (pkg([good,good]),{}),
            (pkg([("../outside",b"no",0o755)]),{}),
            (pkg([("./usr/bin/eld-engine","/not-allowed",0o755)]),{}),
            (pkg([("./usr/bin/eld-engine",payload,0o644)]),{}),
        ]
        for i,(raw,opts) in enumerate(controls):
            with self.subTest(i=i),self.assertRaises(ValueError):self.inspect(raw,**opts)
    def test_outer_link(self):
        target=pathlib.Path(self.dir.name)/"source.ipk"
        target.write_bytes(pkg());self.file.symlink_to(target)
        with self.assertRaises(OSError):receipt(self.file,HASH(pkg()),"0.4.0-r1","aarch64_generic")
if __name__ == "__main__":unittest.main(verbosity=2)
