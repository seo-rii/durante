#!/usr/bin/env bash
# Compare stream callbacks without running a guest.
set -euo pipefail
umask 077
if [[ $# != 1 || ! -f $1/include/dr_api.h ]]; then
    echo "usage: $0 DYNAMORIO_SDK" >&2
    exit 2
fi
sdk=$(realpath -- "$1")
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
revision=2506e48b241f9145f9f002196f33b486cebfdd3c
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

git -C "$root" archive "$revision" -- client | tar -x -C "$work"
source_file="$work/client/durante.c"
sed -n -e '/^SCALAR static void start_stream(/,/^}/p' \
       -e '/^SCALAR static void follow_writeback(/,/^}/p' \
       -e '/^SCALAR static void observe_activity(/,/^}/p' "$source_file" > "$work/before.inc"
patch -s --batch --fuzz=0 -d "$work" -p1 < "$here/entry-stream.patch"
# Both observers use this helper. Count calls to distinguish reuse from fallback.
sed -i '/^SCALAR static inline uint32_t boundary_reads(/a\  ++stream_decodes;' "$source_file"

for mode in inline library; do
    flags=()
    if [[ $mode == inline ]]; then flags=(-DDR_FAST_IR); fi
    gcc -pipe -std=gnu17 -O2 -Wall -Wextra -Werror -DLINUX -DX86_64 "${flags[@]}" \
        -ffunction-sections -Wl,--gc-sections -fno-asynchronous-unwind-tables -fwhole-program \
        -I"$work/client" -I"$work" -I"$sdk/include" -I"$sdk/ext/include" \
        "$here/check-entry-stream.c" -L"$sdk/lib64/release" "-Wl,-rpath,$sdk/lib64/release" \
        -ldynamorio -o "$work/check"
    printf '%s ' "$mode"
    "$work/check"
done
