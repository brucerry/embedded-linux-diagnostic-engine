#!/usr/bin/env bash
# Same-job disposable trust only. Do not export the secret or install on the host.
set -euo pipefail
umask 077
[[ $# == 4 ]]
sdk="$(realpath -- "$1")"
input="$(realpath -- "$2")"
expected="$3"
w="$(realpath -- "$4")"
[[ "$expected" =~ ^[a-f0-9]{64}$ && "${input##*/}" == eld-engine-0.4.0-r1.apk ]]
[[ -f "$input" && ! -L "$2" && -d "$w" && ! -L "$4" && "$(stat -c %u:%a "$w")" == "$(id -u):700" && -z $(ls -A -- "$w") ]]
printf '%s  %s\n' "$expected" "$input" | sha256sum -c -
tool="$sdk/staging_dir/host/bin/apk"
bin="$sdk/staging_dir/host/bin/.apk.bin"
printf '%s  %s\n' 4081b87131cf08cd7203ff81a3793d22e24ab84e8c714b5cd2fb4edf5a7fa9c3 "$tool" 333ac1a66c2d616bedbb3bdf8d1d80fdf4e19f8512e0f4241bf8e865dd710930 "$bin" | sha256sum -c -
apk(){ timeout 12s env -u LD_PRELOAD -u LD_LIBRARY_PATH "$tool" "$@"; }
mkdir -m 700 "$w/keys" "$w/repo"
key="$w/internal.sec.pem"
trap 'rm -f -- "$key"' EXIT
openssl ecparam -name prime256v1 -genkey -noout -out "$key"
openssl ec -in "$key" -pubout -out "$w/keys/fixture.pub.pem" >/dev/null 2>&1
pkg="$w/repo/eld-engine-0.4.0-r1.apk"
index="$w/repo/packages.adb"
install -m 0600 "$input" "$pkg"
printf '%s  %s\n' "$expected" "$pkg" | sha256sum -c -
apk adbdump --format json "$pkg" > "$w/before.json"
# Only the signer reads unsigned bytes, after exact same-job identity was admitted.
apk adbsign --allow-untrusted --sign-key "$key" "$pkg"
apk verify --keys-dir "$w/keys" "$pkg"
apk adbdump --format json "$pkg" > "$w/after.json"
cmp "$w/before.json" "$w/after.json"
apk mkndx --keys-dir "$w/keys" --sign-key "$key" --output "$index" "$pkg"
apk verify --keys-dir "$w/keys" "$pkg" "$index"
printf '%s  %s\n' "$expected" "$input" | sha256sum -c -
signed="$(sha256sum "$pkg" | cut -d' ' -f1)"
indexhash="$(sha256sum "$index" | cut -d' ' -f1)"
test "$signed" != "$expected"
printf '%s %s %s\n' "$expected" "$signed" "$indexhash" > "$w/custody.sha"
