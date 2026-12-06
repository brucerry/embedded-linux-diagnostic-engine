#!/usr/bin/env bash
set -euo pipefail
umask 077
lane="$(cd "$(dirname "$0")" && pwd -P)"
if [[ $# == 0 ]]; then
  w="$(mktemp -d "${RUNNER_TEMP:?}/engine-filogic-stock.XXXXXXXX")"
else
  [[ $# == 1 && ! -L "$1" ]]
  w=$(realpath -- "$1")
  [[ "$w" == "${RUNNER_TEMP:?}"/engine-filogic-stock.* && -d "$w" && "$(stat -c %u:%a "$w")" == "$(id -u):700" && -z $(ls -A -- "$w") ]]
fi
cd "$w"
phase=signed-manifest
trap 'r=$?; if ((r)); then printf "::error title=Stock Filogic image inspection phase::%s exited %d\n" "$phase" "$r"; fi' EXIT
base=https://downloads.openwrt.org/releases/24.10.8/targets/mediatek/filogic
c=(curl -q --proto '=https' --proto-redir '=https' -fLsS --connect-timeout 15 --max-time 80)
"${c[@]}" --max-filesize 600000 "$base/sha256sums" -o sha256sums
"${c[@]}" --max-filesize 8192 "$base/sha256sums.asc" -o sha256sums.asc
key="$lane/../hosted-openwrt-sdk-native-ipk/openwrt-nitrokey.asc"
printf '%s  %s\n' 334d8760642bf986e87ffa4eef3860df11941c38241956a9ebc6d90f8ab6f9a3 "$key" \
 d9e59d34840c91d7ecf44fd4c5f93beb493ce181aafd0d95db8685ef84c635ba sha256sums \
 72ec2c4c570a7b645a6a9ef002e50c638b81f3a0b06967e9980bac8da197da7a sha256sums.asc | sha256sum -c -
phase=stock-manifest-signature
install -d -m 0700 "$PWD/gnupg"
gpg --homedir "$PWD/gnupg" --batch --no-autostart --dearmor --output "$PWD/gnupg/key.gpg" "$key"
gpg --homedir "$PWD/gnupg" --batch --no-options --no-autostart --no-default-keyring --keyring "$PWD/gnupg/key.gpg" --no-auto-key-retrieve --status-fd 1 --verify sha256sums.asc sha256sums > gpg.status 2>gpg.stderr
phase=stock-signed-image-row
name=openwrt-24.10.8-mediatek-filogic-bananapi_bpi-r3-squashfs-sysupgrade.itb
hash=2831f0e803eb9ec27a9faa0653c23bff6a96ab872cbdac919cf5aeb9845cb3fe
python3 -IB - "$lane/admit.py" "$name" "$hash" <<'PY'
import sys,runpy
from pathlib import Path
h=runpy.run_path(sys.argv[1]);h["admit_status"](Path("gpg.status").read_text())
assert h["unique"](Path("sha256sums").read_text().splitlines(),sys.argv[2])==sys.argv[3]
PY
phase=stock-image-download
"${c[@]}" --max-filesize 33554432 "$base/$name" -o "$name"
printf '%s  %s\n' "$hash" "$name" | sha256sum -c -
phase=read-only-rootfs
python3 -IB "$lane/stock-rootfs.py" "$w"
