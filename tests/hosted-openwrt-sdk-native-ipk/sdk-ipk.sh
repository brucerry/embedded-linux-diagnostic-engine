#!/usr/bin/env bash
# Independent diagnostic build only. Never installs, boots, uploads or publishes.
set -euo pipefail
umask 077
phase=control-preflight
trap 'rc=$?; if (( rc )); then printf "::error title=OpenWrt SDK failure phase::%s exited %d\n" "$phase" "$rc"; fi' EXIT
lane=$(cd -- "$(dirname -- "$0")" && pwd -P)
[[ $# == 2 ]]
mode="$1"; work=$(realpath -- "$2")
[[ -d "$work" && ! -L "$2" && "$(stat -c %u:%a "$work")" == "$(id -u):700" && -z $(ls -A -- "$work") ]]
[[ "$mode" == metadata || "$mode" == build ]]
phase=signed-metadata
python3 -IB "$lane/verify_sdk_inputs.py" 24.10.8 "$lane/openwrt-nitrokey.asc" "$lane/sha256sums" "$lane/sha256sums.asc" > "$work/signed.json"
[[ "$mode" == build ]] || exit 0
phase=runner-admission
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && ${RUNNER_OS:-} == Linux && ${RUNNER_ARCH:-} == X64 ]]
[[ "$work" == "${RUNNER_TEMP:?}"/engine-sdk-ipk.* ]]
phase=source-identity
source_root=$(realpath -- "${ENGINE_SOURCE:?}")
source_sha=59b8bab7c037822168bd8480ed3ff4e1c2c089ac
[[ "$(git -C "$source_root" rev-parse HEAD)" == "$source_sha" ]]
[[ "$(git -C "$source_root" rev-parse 'HEAD^{tree}')" == 46390bf87dcc9bde921bfa8c63b735e77c593503 ]]
[[ -z "$(git -C "$source_root" status --porcelain=v1)" ]]
phase=toolchain-preflight
for t in make gcc g++ rsync gawk curl readelf tar zstd rustup; do command -v "$t" >/dev/null; done
[[ $(df -Pm "$work" | awk 'END{print $4}') -ge 4096 ]]
rust=$(dirname -- "$(rustup which --toolchain 1.96.0 cargo)")
[[ "$("$rust/rustc" --version)" == 'rustc 1.96.0 '* ]]
[[ -d "$("$rust/rustc" --print sysroot)/lib/rustlib/aarch64-unknown-linux-musl/lib" ]]
recipe="$source_root/openwrt/Makefile"
[[ "$(git hash-object "$recipe")" == cdaaf3097384bb0a14bcad1f6b4d787f5c7627dd ]]
phase=download-metadata
readarray -t sdk_line < <(python3 -IB - "$work/signed.json" <<'PY'
import json,sys
m=json.load(open(sys.argv[1]))
assert m["openwrt"]=="24.10.8" and m["signedRowsVerified"] is True
print(m["inputs"]["sdk"]["file"]);print(m["inputs"]["sdk"]["sha256"])
PY
)
filename="${sdk_line[0]}"; digest="${sdk_line[1]}"
phase=sdk-download
curl --proto '=https' --proto-redir '=https' -fLsS --connect-timeout 15 --max-time 250 --max-filesize 245000000 \
  "https://downloads.openwrt.org/releases/24.10.8/targets/armsr/armv8/$filename" -o "$work/$filename"
phase=sdk-digest
printf '%s  %s\n' "$digest" "$work/$filename" | sha256sum -c -
phase=sdk-extract
mkdir "$work/sdk"
tar --zstd -xf "$work/$filename" --no-same-owner --no-same-permissions -C "$work/sdk" --strip-components=1
cd "$work/sdk"
[[ -f Makefile && ! -L Makefile && -d package && ! -L package ]]
umask 022
phase=source-stage
install -D -m 0644 "$recipe" package/eld-engine/Makefile
mkdir -m 755 -p package/eld-engine/src
git -C "$source_root" archive "$source_sha" Cargo.toml Cargo.lock LICENSE src | tar -x -C package/eld-engine/src
printf 'CONFIG_PACKAGE_eld-engine=m\n' > .config
export PATH="$rust:$PATH" CARGO_NET_OFFLINE=true
phase=sdk-defconfig
make defconfig
grep -Fx 'CONFIG_PACKAGE_eld-engine=m' .config
phase=sdk-package-metadata
make --no-print-directory -s -C package/eld-engine TOPDIR="$PWD" DUMP=1 > "$work/sdk-package-metadata.txt"
grep -Fxq 'Package: eld-engine' "$work/sdk-package-metadata.txt"
grep -Fxq 'Version: 0.4.0-r1' "$work/sdk-package-metadata.txt"
grep -Fxq 'Type: ipkg' "$work/sdk-package-metadata.txt"
phase=sdk-compile
make -j2 package/eld-engine/compile OPENWRT_RUST_TARGET=aarch64-unknown-linux-musl V=s
phase=ipk-discovery
mapfile -t outputs < <(find bin -name eld-engine_0.4.0-r1_aarch64_generic.ipk -type f -print)
[[ ${#outputs[@]} == 1 ]]
pkg=$(realpath -- "${outputs[0]}")
[[ "$pkg" == "$work/sdk/bin/"* ]]
pkg_hash=$(sha256sum "$pkg" | cut -d' ' -f1)
phase=ipk-verify
python3 -B "$lane/inspect_sdk_payload.py" "$pkg" "$pkg_hash" > "$work/ipk-receipt.json"
