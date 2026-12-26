#!/usr/bin/env bash
# Exercise the same packed words in both SDK modes without a guest process.
set -euo pipefail
umask 077
if [[ $# != 1 || ! -f $1/include/dr_api.h ]]; then
    echo "usage: $0 DYNAMORIO_SDK" >&2
    exit 2
fi
sdk=$(realpath "$1")
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
revision=d550754de2d0072920c0dcbded48c4ca22a47bcf
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# The patch leaves every helper called by the two decoders identical.
git -C "$root" archive "$revision" -- client | tar -x -C "$work"
sed -n '/^SCALAR static inline uint32_t boundary_reads(/,/^}/p' "$work/client/durante.c" |
    sed 's/ boundary_reads(/ previous_reads(/' > "$work/before.inc"
patch -s --batch --fuzz=0 -d "$work" -p1 < "$here/entry-lookup.patch"
for mode in inline library; do
    flags=()
    if [[ $mode == inline ]]; then flags=(-DDR_FAST_IR); fi
    gcc -pipe -std=gnu17 -O2 -Wall -Wextra -Werror -DLINUX -DX86_64 "${flags[@]}" \
        -ffunction-sections -Wl,--gc-sections -fno-asynchronous-unwind-tables -fwhole-program \
        -DCLIENT_SOURCE='"durante.c"' -DPREVIOUS_READS='"before.inc"' \
        -I"$work/client" -I"$work" -I"$sdk/include" -I"$sdk/ext/include" \
        "$here/check-boundary-reads.c" -L"$sdk/lib64/release" "-Wl,-rpath,$sdk/lib64/release" \
        -ldynamorio -o "$work/check"
    printf '%s ' "$mode"
    "$work/check"
done
