#!/usr/bin/env bash
# Recreate the six historical ELF files from the two original compiler
# layers. No daemon, image import or network access is needed.
set -euo pipefail
umask 077
if [[ $# != 3 ]]; then
    echo "usage: bash rebuild_rome.sh AONOHAKO REFERENCE NEW_DIRECTORY" >&2
    exit 2
fi
repo=$(realpath "$1")
ref=$(realpath "$2")
out=$(realpath -m "$3")
cd "$(dirname "$0")/../.."

image="$ref/bundle/image.tar.gz"
test "$(sha256sum < "$image")" = '655870f2a7033bbea2857cbfb68b1ed9b6fe75d47d31184e7c91d365190afab0  -'
mkdir -- "$out"
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
sandbox=(bwrap --unshare-all --die-with-parent --clearenv --setenv PATH /usr/bin:/bin)
for layer in e95a6c7ea7d49b37920899b023ecd0e32796c976c1748491f76cae53ba86d13a \
             a1a0bdecb34d5b91fd581c823e5a534aa96b453b8d63397d2e24d509be547319
do
    tar -Oxzf "$image" "blobs/sha256/$layer" |
        "${sandbox[@]}" --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
        --proc /proc --dev /dev --bind "$root" /tree --chdir /tree -- /usr/bin/tar --no-same-owner -xzf -
done
mkdir -p "$root/work"

python3 -B - "$repo" "$ref" "$out" "$root" "${sandbox[@]}" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

from experiments.locality import rome
from experiments.locality.archive_panel import verified

repo, ref, out, root = map(Path, sys.argv[1:5])
doc = json.loads(verified((repo / rome.DOCUMENT).read_bytes(), rome.QUALIFICATION))
corpus = json.loads(verified((ref / "bundle/combined.json").read_bytes(), doc["protocol"]["combined_manifest_sha256"]))
for item in corpus["workloads"]:
    spec = doc["external_workloads"][item["id"]]
    case = out / item["id"]
    case.mkdir()
    # Preserve the registered line endings exactly.
    (case / "Main.cpp").write_bytes(verified(item["source"].encode(), spec["source_sha256"]))
    subprocess.run([*sys.argv[5:], "--ro-bind", root, "/", "--proc", "/proc", "--dev", "/dev",
                    "--tmpfs", "/tmp", "--bind", case, "/work", "--chdir", "/work", "--", "/usr/bin/g++",
                    *doc["software"]["compiler_flags"].split(), "Main.cpp", "-o", "Main"], check=True, timeout=90)
    verified((case / "Main").read_bytes(), spec["binary_sha256"])
PY
python3 -B -m experiments.locality.rome --verify-only --aonohako "$repo" --reference "$ref" --binaries "$out"
