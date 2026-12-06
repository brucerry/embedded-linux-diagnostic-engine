"""Read-only metadata and payload custody for the pinned OpenWrt 24.10 IPK dialect."""
import argparse, gzip, hashlib, io, json, os, re, stat, tarfile
from pathlib import Path

CAP = 12 * 1024 * 1024
OUTER = {"debian-binary", "data.tar.gz", "control.tar.gz"}
DIRS = {"", "usr", "usr/bin"}
HASH = lambda x: hashlib.sha256(x).hexdigest()

def fail(reason):
    raise ValueError(reason)

def read_private(file):
    fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= CAP:
            fail("unsafe input")
        raw = f.read(CAP + 1)
        after = os.fstat(f.fileno())
        if len(raw) != before.st_size or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ):
            fail("input changed")
        return raw

def members(compressed, allowed_files, allowed_dirs):
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as g:
        raw = g.read(CAP + 1)
    if len(raw) > CAP:
        fail("archive budget exceeded")
    seen, result = set(), {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as a:
        for idx, member in enumerate(a):
            if idx >= 64:
                fail("member count exceeded")
            name = member.name
            if name.startswith("./"):
                name = name[2:]
            if name == ".":
                name = ""
            if name in seen:
                fail("duplicate member")
            seen.add(name)
            if member.isdir() and name in allowed_dirs:
                continue
            if not member.isfile() or name not in allowed_files or member.sparse:
                fail("unexpected member")
            if member.size <= 0 or member.size > CAP:
                fail("member budget exceeded")
            stream = a.extractfile(member)
            if not stream:
                fail("missing member")
            with stream:
                data = stream.read(member.size + 1)
            if len(data) != member.size:
                fail("truncated member")
            result[name] = (data, member.mode)
    return result

def control_fields(raw):
    if len(raw) > 16384:
        fail("control metadata budget exceeded")
    fields = {}
    for line in raw.decode("utf-8", errors="strict").splitlines():
        if not line or line[0].isspace():
            continue
        field, sep, value = line.partition(":")
        if not sep or not re.fullmatch(r"[A-Za-z0-9-]{1,40}", field) or field in fields:
            fail("invalid control field")
        fields[field] = value.strip()
    return fields

def receipt(file, expected, version, arch):
    raw = read_private(file)
    if HASH(raw) != expected or file.suffix != ".ipk":
        fail("wrong package identity")
    outer = members(raw, OUTER, set())
    if set(outer) != OUTER or outer["debian-binary"][0] != b"2.0\n":
        fail("wrong package format")
    # The actual SDK can include standard lifecycle hooks; record them, never run them.
    control = members(outer["control.tar.gz"][0],
                      {"control", "postinst", "prerm", "conffiles", "postinst-pkg", "prerm-pkg"}, {""})
    fields = control_fields(control["control"][0]) if "control" in control else {}
    if [fields.get(k) for k in ["Package", "Version", "Architecture"]] != ["eld-engine", version, arch]:
        fail("package metadata mismatch")
    data = members(outer["data.tar.gz"][0], {"usr/bin/eld-engine"}, DIRS)
    if set(data) != {"usr/bin/eld-engine"}:
        fail("missing payload")
    payload, mode = data["usr/bin/eld-engine"]
    if mode != 0o755 or not payload.startswith(b"\x7fELF"):
        fail("wrong executable shape")
    return dict(family="ipk", package=fields["Package"], version=version, architecture=arch,
                packageSHA=expected, packagePayloadSHA=HASH(payload), payloadBytes=len(payload),
                command="/usr/bin/eld-engine", dependencyMetadata=fields.get("Depends"),
                controlMembers=sorted(control), unpacked=False, executed=False, elfAbiVerified=False,
                provenanceVerified=False, runtimeQualified=False, publicationAuthorized=False)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("--expected-sha256", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--architecture", default="aarch64_cortex-a53", choices=["aarch64_cortex-a53"])
    a=p.parse_args()
    try:
        print(json.dumps(receipt(a.file, a.expected_sha256, a.version, a.architecture),sort_keys=True))
    except (ValueError, OSError, EOFError, tarfile.TarError) as error:
        p.exit(2, f"IPK refused: {error}\n")
