#!/bin/sh
set -eu
phase=stock
trap 'r=$?; if [ "$r" -ne 0 ]; then echo "ENGINE_APK_FAIL=$phase"; fi' EXIT
p=/engine-apk-qa
test "$(uname -r)" = 6.12.112
test "$(uname -m)" = aarch64
grep -Fx "DISTRIB_RELEASE='25.12.6'" /etc/openwrt_release
grep -Fx "DISTRIB_TARGET='armsr/armv8'" /etc/openwrt_release
test "$(cat /etc/apk/arch)" = aarch64_generic
test "$(ls --color=never /sys/class/net)" = lo
test ! -e /usr/bin/eld-engine
if apk info -e eld-engine >/dev/null 2>&1; then exit 17; fi
apk info -W /lib/ld-musl-aarch64.so.1 | grep -F 'libc-1.2.5-r5'
apk info -W /lib/libgcc_s.so.1 | grep -F 'libgcc1-14.3.0-r5'
phase=signature
read -r pkg index payload < "$p/identity"
cd "$p/repo"
printf '%s  eld-engine-0.4.0-r1.apk\n%s  packages.adb\n' "$pkg" "$index" | sha256sum -c -
apk verify --no-network --keys-dir "$p/keys" eld-engine-0.4.0-r1.apk packages.adb
echo "ENGINE_APK_HASH=$pkg"
echo "ENGINE_PAYLOAD_HASH=$payload"
echo ENGINE_APK_PHASE=stock
phase=install
apk add --no-network --repositories-file "$p/repositories" --keys-dir "$p/keys" eld-engine
apk info -W /usr/bin/eld-engine | grep -F 'eld-engine-0.4.0-r1'
printf '%s  /usr/bin/eld-engine\n' "$payload" | sha256sum -c -
test -x /usr/bin/eld-engine
echo ENGINE_APK_PHASE=installed
phase=execute
/usr/bin/eld-engine --help >/dev/null
echo ENGINE_CPU_BEGIN
/usr/bin/eld-engine cpu availability > /tmp/engine-apk-cpu.json
cat /tmp/engine-apk-cpu.json
printf "\n"
echo ENGINE_CPU_END
echo ENGINE_APK_PHASE=executed
phase=remove
apk del --no-network --repositories-file "$p/repositories" --keys-dir "$p/keys" eld-engine
test ! -e /usr/bin/eld-engine
if apk info -e eld-engine >/dev/null 2>&1; then exit 18; fi
apk info -W /lib/ld-musl-aarch64.so.1 | grep -F 'libc-1.2.5-r5'
apk info -W /lib/libgcc_s.so.1 | grep -F 'libgcc1-14.3.0-r5'
echo ENGINE_APK_PHASE=removed
echo ENGINE_APK_DONE=yes
