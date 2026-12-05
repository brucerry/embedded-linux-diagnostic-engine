#!/bin/sh
set -eu
printf 'GUEST_KERNEL=%s\n' "$(uname -r)"
printf 'GUEST_ARCH=%s\n' "$(uname -m)"
e=/engine-qa/eld-engine
v="$(sha256sum "$e")"; v="${v%% *}"
test "$v" = ENGINE_SHA_FROM_SAME_JOB
printf 'GUEST_ENGINE_HASH=%s\n' "$v"
send() {
    name="$1"; file="/tmp/eld-qa-$name.json"
    sum="$(sha256sum "$file")"; sum="${sum%% *}"
    printf 'GUEST_RECORD %s %s\n' "$name" "$sum"
    cat "$file"
    printf '\nGUEST_RECORD_END %s\n' "$name"
}
kernel_evidence() {
    printf '{"masks":{'
    comma=''
    for name in online offline present possible; do
        path=/sys/devices/system/cpu/$name
        printf '%s"%s":' "$comma" "$name"
        if [ -r "$path" ]; then
            val="$(cat "$path")"
            case "$val" in *[!0-9,-]*) exit 2;; esac
            printf '"%s"' "$val"
        else printf 'null'; fi
        comma=,
    done
    printf '},"pressure":{'
    comma=''
    for name in cpu memory io; do
        path=/proc/pressure/$name
        printf '%s"%s":' "$comma" "$name"
        if [ -r "$path" ]; then
            val="$(tr '\n' '|' < "$path")"
            case "$val" in *\"*|*\\*) exit 2;; esac
            printf '"%s"' "$val"
        else printf 'null'; fi
        comma=,
    done
    printf '}}\n'
}
kernel_evidence > /tmp/eld-qa-before.json
"$e" cpu availability > /tmp/eld-qa-cpu-masks.json
"$e" pressure > /tmp/eld-qa-pressure.json
"$e" pressure series --samples 2 --interval-ms 100 > /tmp/eld-qa-pressure-series.json
kernel_evidence > /tmp/eld-qa-after.json
for name in before cpu-masks pressure pressure-series after; do send "$name"; done
echo GUEST_PROBE_DONE=yes
