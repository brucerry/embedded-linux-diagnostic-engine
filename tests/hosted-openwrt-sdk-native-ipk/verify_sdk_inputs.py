"""Verify signed upstream input names and digests without fetching/executing the SDK."""
import hashlib,json,pathlib,re,subprocess,sys,tempfile
key='334d8760642bf986e87ffa4eef3860df11941c38241956a9ebc6d90f8ab6f9a3'
signer='92C561DE55AE6552F3C736B82B0151090606D1D9'
primary='8A8BC12F46B836C0F9CDB36F1D53D1877742E911'
cfg={
 "24.10.8":dict(manifest="108da481773a0c4fdb09642272f4a207358101423af26b67166c9347f12fb33e",
    signature="5942017f136f5e06a76d4b92cd062c5f0498b9090fe18713a7c2641aed0c5f1f",
    sdk=("openwrt-sdk-24.10.8-armsr-armv8_gcc-13.3.0_musl.Linux-x86_64.tar.zst","5f430f5b30c9ea6dc472710356c139abf916b7ebd5de14e108e9cc204f40a2a4"),
    rootfs=("openwrt-24.10.8-armsr-armv8-rootfs.tar.gz","eab7e31f508ff0af1d47afc779eb08f237bb0f1cec5014592afe4893a06318a3"),
    kernel=("openwrt-24.10.8-armsr-armv8-generic-kernel.bin","ccc97f1598224e73a5f75fb1612c284db037f02fa050d1a18b5b2ee93631e37e"),
    initramfs=("openwrt-24.10.8-armsr-armv8-generic-initramfs-kernel.bin","49e731ff5ce62470241f4f657953b988c33fe4d587eee328f1560729950ab346"),
    feeds=("feeds.buildinfo","8abf2a8ca51671f8bae637cfc79d8dc2a07d9d5029f1f97c18e46a91d7760da3"),
    version=("version.buildinfo","894447c7a22ab38497cbc35494a40453b80c6c03a6c2fba5c38a25d4e24916b6")),
 "25.12.6":dict(manifest="eef9bcd2a1c517436a3bf9a1cee060d22e959e29a3e725ff108c92ee60ca5ec8",
    signature="35f356826e4d886b390385866e97d31c498594c3058ae05e220aeb459084e175",
    sdk=("openwrt-sdk-25.12.6-armsr-armv8_gcc-14.3.0_musl.Linux-x86_64.tar.zst","cbf3343bc3d6dc6180fc84077b966c13596a79904adaadbfe68409d563b0b596"),
    rootfs=("openwrt-25.12.6-armsr-armv8-generic-targz-rootfs.tar.gz","b781548d30886845176fee8256e115188029de0c42af252ffc6ea94a62794381"),
    kernel=("openwrt-25.12.6-armsr-armv8-generic-kernel.bin","2b9ce48df5536e993ee691339057828488e4a31be9c2bb5d3f6120f1135fcbb0"),
    feeds=("feeds.buildinfo","037f68494e8cf059f7cb49dbce7e0f73a3da4db1e73b2b8b7477ff2d2676f40b"),
    version=("version.buildinfo","47cc6a2e45cd952f6b4d5edaf3ba2259a038a8f7f834b37edcdac78f97078c9c")),
}
def match(k,pub,manifest,sig):
    e=cfg[k]
    def checked(p,expected,maxlen):
        if p.is_symlink() or not p.is_file() or p.stat().st_size>maxlen:
            raise ValueError("wrong input file")
        b=p.read_bytes()
        if hashlib.sha256(b).hexdigest()!=expected: raise ValueError("pinned input digest mismatch")
        return b
    raw=checked(manifest,e['manifest'],512*1024)
    s=checked(sig,e['signature'],16*1024)
    a=checked(pub,key,64*1024)
    with tempfile.TemporaryDirectory() as folder:
        d=pathlib.Path(folder)
        for name,value in [('manifest',raw),('signature',s),('key',a)]:(d/name).write_bytes(value)
        subprocess.run(['gpg','--homedir',folder,'--no-autostart','--batch','--dearmor',
                        '--output',str(d/'key.gpg'),str(d/'key')],check=True,timeout=5,capture_output=True)
        clock=subprocess.run(['gpg','--homedir',folder,'--no-autostart','--batch','--no-options','--no-default-keyring',
                            '--keyring',str(d/'key.gpg'),'--no-auto-key-retrieve','--status-fd','1','--verify',
                            str(d/'signature'),str(d/'manifest')],check=True,timeout=5,capture_output=True,text=True).stdout
        signed=[l.split() for l in clock.splitlines() if l.startswith('[GNUPG:] VALIDSIG ')]
        if len(signed)!=1 or signed[0][2]!=signer or signed[0][-1]!=primary or re.search(r'BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|EXPSIG',clock):
            raise ValueError("signature or signer mismatch")
    listed={}
    lines=raw.decode('utf-8').splitlines()
    for name in ('sdk','rootfs','kernel','feeds','version') + (('initramfs',) if k=='24.10.8' else ()):
        filename,digest=e[name]
        row=[l for l in lines if l.endswith(' *'+filename)]
        if row!=[digest+' *'+filename]: raise ValueError("missing or ambiguous signed input row")
        listed[name]={'file':filename,'sha256':digest}
    return dict(openwrt=k,target='armsr/armv8',manifest=e['manifest'],signature=e['signature'],
        signer=signer,primary=primary,inputs=listed,signedRowsVerified=True,archiveBytesVerified=False,
        packageBuilt=False,guestQualified=False)

if __name__=='__main__':
    print(json.dumps(match(sys.argv[1],*map(pathlib.Path,sys.argv[2:])),sort_keys=True))
