#!/bin/sh
set -eu
umask 077
test "$(uname -r)" = 6.6.144
test "$(uname -m)" = aarch64
grep -Fxq "DISTRIB_RELEASE='24.10.8'" /etc/openwrt_release
test "$(ls -1 /sys/class/net)" = lo
test "$#" = 0
IFS=' ' read -r package_sha payload_sha extra < /engine-ipk-qa/identity
test -z "$extra"
case "$package_sha$payload_sha" in *[!0-9a-f]*) exit 1;; esac
test "${#package_sha}" = 64
test "${#payload_sha}" = 64
ipk=/engine-ipk-qa/eld-engine_0.4.0-r1_aarch64_generic.ipk
owned=/usr/bin/eld-engine
test -f "$ipk" && test ! -L "$ipk"
printf '%s  %s\n' "$package_sha" "$ipk" | sha256sum -c - >/dev/null
opkg print-architecture | grep -Eq '^arch aarch64_generic [1-9][0-9]*$'
opkg search /lib/libgcc_s.so.1 | grep -Eq '^libgcc1 - 13\.3\.0-r4$'
opkg list-installed | grep -Fxq 'libc - 1.2.5-r4'
test ! -e "$owned" && test ! -L "$owned"
if opkg list-installed | grep -q '^eld-engine - '; then exit 1; fi
echo ENGINE_IPK_PHASE=stock
opkg install "$ipk"
opkg list-installed | grep -Fxq 'eld-engine - 0.4.0-r1'
opkg search "$owned" | grep -Fxq 'eld-engine - 0.4.0-r1'
test -x "$owned" && test ! -L "$owned"
printf '%s  %s\n' "$payload_sha" "$owned" | sha256sum -c - >/dev/null
echo ENGINE_IPK_PHASE=installed
"$owned" cpu availability > /tmp/engine-ipk-cpu.json
n="$(wc -c < /tmp/engine-ipk-cpu.json)"
test "$n" -gt 0 && test "$n" -le 8192
echo ENGINE_IPK_PHASE=executed
opkg remove eld-engine
test ! -e "$owned" && test ! -L "$owned"
if opkg list-installed | grep -q '^eld-engine - '; then exit 1; fi
opkg search /lib/libgcc_s.so.1 | grep -Fxq 'libgcc1 - 13.3.0-r4'
printf 'ENGINE_IPK_PHASE=removed\nENGINE_IPK_HASH=%s\nENGINE_PAYLOAD_HASH=%s\n' "$package_sha" "$payload_sha"
printf 'ENGINE_CPU_BEGIN\n'; cat /tmp/engine-ipk-cpu.json; printf '\nENGINE_CPU_END\n'
echo ENGINE_IPK_DONE=yes
