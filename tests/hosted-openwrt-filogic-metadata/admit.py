import hashlib,json,re,sys
from pathlib import Path
SDK="openwrt-sdk-24.10.8-mediatek-filogic_gcc-13.3.0_musl.Linux-x86_64.tar.zst"
SDK_SHA="d9fd074f281823a3023e8f6a73aaac598018c898ec9ac4d1c507b596930d7482"
PROFILE_SHA="e239076ca8e7818183e4d20d91be221ee0467ab57eaf8d497decfb5393c7a1a3"
SIGNER="92C561DE55AE6552F3C736B82B0151090606D1D9"
PRIMARY="8A8BC12F46B836C0F9CDB36F1D53D1877742E911"
def digest(data):return hashlib.sha256(data).hexdigest()
def unique(lines,name):
    rows=[line for line in lines if line.endswith(" *"+name)]
    if len(rows)!=1 or not re.fullmatch("[a-f0-9]{64}",rows[0][:64]) or rows[0][64:]!=" *"+name:
        raise ValueError("signed-row")
    return rows[0][:64]
def admit_status(raw):
    sig=[line.split() for line in raw.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
    if len(sig)!=1 or len(sig[0])<12 or sig[0][2]!=SIGNER or sig[0][-1]!=PRIMARY:
        raise ValueError("signer")
    if re.search(r"BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|EXPSIG",raw):raise ValueError("invalid-signature-status")
def main(d):
    blob=(d/"sha256sums").read_bytes()
    sig=(d/"sha256sums.asc").read_bytes()
    admit_status((d/"gpg.status").read_text())
    lines=blob.decode("utf-8").splitlines()
    assert unique(lines,SDK)==SDK_SHA
    p=(d/"profiles.json").read_bytes(); v=(d/"version.buildinfo").read_bytes()
    assert unique(lines,"profiles.json")==digest(p)==PROFILE_SHA
    assert unique(lines,"version.buildinfo")==digest(v)
    c=json.loads(p); board=c["profiles"]["bananapi_bpi-r3"]
    assert c["target"]=="mediatek/filogic" and c["arch_packages"]=="aarch64_cortex-a53"
    assert c["version_number"]=="24.10.8" and c["version_code"]==v.decode().strip()
    assert "bananapi,bpi-r3" in board["supported_devices"]
    print("::notice title=Signed Filogic SDK metadata::"+json.dumps(dict(target=c["target"],architecture=c["arch_packages"],release=c["version_number"],revision=c["version_code"],board="bananapi_bpi-r3",sdkSHA=SDK_SHA,profilesSHA=PROFILE_SHA,versionSHA=digest(v),manifestSHA=digest(blob),signatureSHA=digest(sig),signer=SIGNER,signatureVerified=True,sdkArchiveVerified=False,packageBuilt=False,physicalQualified=False,publicationAuthorized=False),sort_keys=True))
if __name__=="__main__": main(Path(sys.argv[1]))
