#!/bin/sh
# Reproduce the single release core bound to the frontier measurements.
set -eu
umask 077

cmake_version=$(cmake --version | sed -n '1p')
if [ "$cmake_version" != 'cmake version 3.25.1' ] || [ "$(gcc -dumpfullversion)" != '12.2.0' ]; then
    echo 'Use the registered Debian Bookworm toolchain (CMake 3.25.1, GCC 12.2.0).' >&2
    exit 1
fi

# The release core embeds the source path, build timestamp and debug-file CRC.
# Require a new directory; the registered path is inside the original builder.
base=/var/tmp/durante13
mkdir -m 700 "$base"
session="$base/source/toolkit/.sdk/runtime/runtime-build-sfq4rnk7"
mkdir -p "$session/tmp"
cd "$session"

source_commit=6847bb210bea0ca11d1bf47704383d6a075da490
patch_commit=6b4d74f248235f8f616aa5b8e151ca0db5a029de
curl -fsSL "https://codeload.github.com/DynamoRIO/dynamorio/tar.gz/$source_commit" -o source.tar.gz
for name in dynamorio-vfork-lifetime dynamorio-code-replay; do
    curl -fsSL "https://raw.githubusercontent.com/seo-rii/durante/$patch_commit/toolkit/patches/$name.patch" -o "$name.patch"
done
sha256sum -c - <<'SUMS'
e2b7d3f1917ff64e644b81efd96a610a3c622f4857c75593fef5d5e581c231f6  source.tar.gz
bc899631e407d25e36bccdee29cf9a8451f479ea925a0f5d3d59781f9cf0e159  dynamorio-vfork-lifetime.patch
aad0137aadca8a0932ca22f67ea95260880eb6bb93a229fd540c01241dc80d9d  dynamorio-code-replay.patch
SUMS

tar -xzf source.tar.gz
source_dir="$session/dynamorio-$source_commit"
for name in dynamorio-vfork-lifetime dynamorio-code-replay; do
    patch --batch --forward --fuzz=0 -p1 -d "$source_dir" -i "$session/$name.patch"
done
unset CC CXX CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_GENERATOR
export TMPDIR="$session/tmp" TZ=UTC SOURCE_DATE_EPOCH=1795824460
cmake -S "$source_dir" -B "$session/build-release" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_POLICY_DEFAULT_CMP0067=NEW -DCMAKE_C_STANDARD=17 -DCMAKE_C_STANDARD_REQUIRED=ON \
    -DVERSION_NUMBER=11.3.0 -DBUILD_NUMBER=1 -DBUILD_EXT=OFF -DBUILD_TOOLS=OFF \
    -DBUILD_DOCS=OFF -DBUILD_TESTS=OFF -DBUILD_SAMPLES=OFF -DBUILD_CLIENTS=OFF
cmake --build "$session/build-release" --target dynamorio -j4
cd "$session/build-release/lib64/release"
sha256sum -c - <<'SUMS'
621b4ac63d0b2641574e42dba1cbd0bf71f4ec102d22fe1a2cc5305405ff6b0f  libdynamorio.so
bcf3290f1ad4d8d462e8b303b456e7df8eeb62f38efde8e3bad98f372f2d45d5  libdynamorio.so.debug
SUMS
printf 'Verified release core: %s/libdynamorio.so\n' "$PWD"
