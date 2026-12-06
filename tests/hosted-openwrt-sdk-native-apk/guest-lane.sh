#!/usr/bin/env bash
set -euo pipefail
umask 077
lane="$(cd "$(dirname "$0")" && pwd -P)"
work="$(realpath "$1")"
[[ "$work" == "${RUNNER_TEMP:?}"/engine-sdk-apk.* ]]
phase=read-build-receipt
trap 'r=$?; if ((r)); then printf "::error title=OpenWrt guest failure phase::%s exited %d\n" "$phase" "$r"; fi' EXIT
read -r pkg_sha payload_sha < <(python3 -IB - "$work/apk-receipt.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
assert r["elfAbiVerified"] is True and r["metadataMatchesStaged"] is True and r["installed"] is False
assert r["architecture"]=="aarch64_generic"
print(r["packageSHA"],r["payloadSHA"])
PY
)
mapfile -t pkg < <(find "$work/sdk/bin" -type f -name eld-engine-0.4.0-r1.apk)
[[ ${#pkg[@]} == 1 ]]
phase=sign-disposable-copy
install -d -m 0700 "$work/guest-repo"
bash "$lane/sign-fixture-archive.sh" "$work/sdk" "${pkg[0]}" "$pkg_sha" "$work/guest-repo"
read -r unsigned signed index < "$work/guest-repo/custody.sha"
[[ "$unsigned" == "$pkg_sha" ]]
key=$(sha256sum "$work/guest-repo/keys/fixture.pub.pem"); key=${key%% *}
phase=stock-image
name=openwrt-25.12.6-armsr-armv8-generic-initramfs-kernel.bin
image_sha=2b1f0796ec31201b609643beca48de20d75f2879104a20adba327cbaf64b5f2b
grep -Fx "$image_sha *$name" "$lane/sha256sums"
curl --proto '=https' --proto-redir '=https' -fLsS --connect-timeout 15 --max-time 150 --max-filesize 60000000 \
  "https://downloads.openwrt.org/releases/25.12.6/targets/armsr/armv8/$name" -o "$work/$name"
printf '%s  %s\n' "$image_sha" "$work/$name" | sha256sum -c -
phase=ingress
ingress=$(python3 -IB "$lane/make-apk-ingress.py" "$work/guest-repo" "$lane/lifecycle.sh" "$work/ingress.cpio" "$key" "$signed" "$index" "$payload_sha")
phase=stock-offline-lifecycle
python3 -IB "$lane/guest-driver.py" "$work/$name" "$work/ingress.cpio" "$ingress" "$signed" "$payload_sha" > "$work/guest-receipt.json"
python3 -IB - "$work/guest-receipt.json" "$unsigned" "$index" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
assert r["installed"] and r["executed"] and r["removed"] and not r["nic"]
print("::notice title=OpenWrt signed APK offline lifecycle::"+json.dumps(dict(r,unsignedPackageSHA=sys.argv[2],signedIndexSHA=sys.argv[3]),sort_keys=True))
PY
