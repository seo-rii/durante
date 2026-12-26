#!/usr/bin/env bash
# Compare the translated blocks before and after planning store checkpoints.
set -euo pipefail
umask 077
if [[ $# != 1 || ! -f $1/include/dr_api.h ]]; then
    echo "usage: $0 DYNAMORIO_SDK" >&2
    exit 2
fi
sdk=$(realpath -- "$1")
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
revision=1081e0d7bd7aaef159a5e69883b55428264afad3
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
export DYNAMORIO_OPTIONS='-vm_size 32M -vmheap_size 32M'
ulimit -c 0

git -C "$root" archive "$revision" -- client | tar -x -C "$work"
for version in before after; do
    if [[ $version == after ]]; then
        git -C "$work" apply --whitespace=error-all "$here/translation-writes.patch"
    fi
    for mode in inline library; do
        flags=()
        if [[ $mode == inline ]]; then flags=(-DDR_FAST_IR); fi
        gcc -pipe -std=gnu17 -O1 -fwhole-program -fno-semantic-interposition \
            -ffunction-sections -Wl,--gc-sections -Wall -Wextra -Werror -DLINUX -DX86_64 \
            "${flags[@]}" -I"$work/client" -I"$sdk/include" -I"$sdk/ext/include" \
            "$here/check-translation-writes.c" -L"$sdk/lib64/release" "-Wl,-rpath,$sdk/lib64/release" \
            -ldynamorio -o "$work/check"
        trace="$work/$version-$mode"
        for out in "$trace" "$work/repeat"; do
            "$work/check" > "$out" 2> "$out.summary" || {
                cat "$out.summary" >&2
                exit 1
            }
        done
        cmp "$trace" "$work/repeat"
        cmp "$trace.summary" "$work/repeat.summary"
        if [[ $trace == "$work/before-inline" ]]; then
            cat "$trace.summary"
        else
            cmp "$work/before-inline" "$trace"
            cmp "$work/before-inline.summary" "$trace.summary"
        fi
        printf '%s %s ' "$version" "$mode"
        sha256sum < "$trace"
    done
done
