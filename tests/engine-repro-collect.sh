#!/usr/bin/env bash
set -euo pipefail
umask 077
test "$RUNNER_ENVIRONMENT:$RUNNER_OS:$RUNNER_ARCH" = github-hosted:Linux:X64
test "$ImageOS" = ubuntu22
test -n "$ImageVersion"
test "$RUSTUP_TOOLCHAIN" = 1.96.0
test "$(git -C control rev-parse HEAD)" = "$GITHUB_SHA"
test "$(git -C product rev-parse HEAD)" = "$PRODUCT_SHA"
test "$(git -C product rev-parse 'HEAD^{tree}')" = "$PRODUCT_TREE"
test -z "$(git -C product status --porcelain)"
base=$(mktemp -d "$RUNNER_TEMP/engine-repro-build.XXXXXXXX")
# This builder independently refuses dirty source and unpinned Rust. GITHUB_SHA belongs
# to the controller on this job; pass the freshly verified exact product SHA to the builder.
(cd product; GITHUB_SHA="$PRODUCT_SHA" bash scripts/build-preflight-assets.sh "$base/output")
cc=$(readlink -f "$(command -v cc)")
ld=$(readlink -f "$(command -v ld)")
rustroot=$(rustc --print sysroot)
lock=$(sha256sum product/Cargo.lock | cut -d ' ' -f1)
boot=$(sha256sum /proc/sys/kernel/random/boot_id | cut -d ' ' -f1)
inputs=$({
 printf '%s\n' "$ImageOS" "$ImageVersion" "$lock"
 rustc -Vv
 dpkg-query -W gcc libc6 libc6-dev binutils
 sha256sum "$cc" "$ld" "$rustroot/lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-lld"
} | sed "s@$rustroot@<rust-root>@g" | sha256sum | cut -d ' ' -f1)
test -z "$(git -C product status --porcelain)"
python3 - "$base/output/assets" "$boot" "$inputs" <<'PYTHON'
import hashlib,json,os,pathlib,re,sys
p=pathlib.Path(sys.argv[1]); manifest=json.loads((p/'eld-engine-release-manifest.json').read_text())
assert manifest['source_commit']==os.environ['PRODUCT_SHA'] and manifest['version']=='v0.4.0-preflight'
names={'eld-engine-linux-aarch64-musl','eld-engine-linux-x86_64-gnu'}
assert {r['file'] for r in manifest['assets']}==names and len(manifest['assets'])==2
rows={}
for r in manifest['assets']:
    f=p/r['file']; digest=hashlib.sha256(f.read_bytes()).hexdigest()
    assert digest==r['sha256'] and f.stat().st_size==r['bytes'] and r['qualified_targets']==[]
    rows[r['file']]=[digest,r['bytes']]
record=dict(source=manifest['source_commit'],tree=os.environ['PRODUCT_TREE'],inputs=sys.argv[3],boot=sys.argv[2],rows=rows)
assert all(re.fullmatch('[a-f0-9]{64}',record[k]) for k in ('boot','inputs'))
with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf-8') as out:
    out.write('receipt='+json.dumps(record,separators=(',',':'),sort_keys=True)+'\n')
PYTHON
