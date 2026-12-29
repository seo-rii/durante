#!/usr/bin/env bash
# Verify the six callback operands in both clients without executing a guest.
set -euo pipefail
umask 077
if [[ $# != 1 || ! -f $1/include/dr_api.h ]]; then
    echo "usage: $0 DYNAMORIO_SDK" >&2
    exit 2
fi
sdk=$(realpath -- "$1")
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
revision=3c1b2cc7e7e308826e755510063aa62270a11571
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git -C "$root" archive "$revision" -- client | tar -x -C "$work"
export DYNAMORIO_OPTIONS="-vm_size 32M -vmheap_size 32M"
for mode in regular compact; do
    if [[ $mode == compact ]]; then
        patch -s --batch --fuzz=0 -d "$work" -p1 < "$here/tls-offset.patch"
    fi
    gcc -pipe -std=gnu17 -O0 -Wall -Wextra -Werror -DLINUX -DX86_64 -DDR_FAST_IR \
        -ffunction-sections -fdata-sections -Wl,--gc-sections \
        "-DCLIENT_SOURCE=\"$work/client/durante.c\"" -I"$sdk/include" -I"$sdk/ext/include" \
        "$here/tls-offset.c" -L"$sdk/lib64/release" "-Wl,-rpath,$sdk/lib64/release" \
        -ldynamorio -o "$work/check"
    "$work/check" "$mode"
done
