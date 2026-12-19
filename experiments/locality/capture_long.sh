#!/usr/bin/env bash
# Run the first-party worker schedules or the complete registered replay.
# The existing image, Go modules and Durante installation must be local.
set -euo pipefail
umask 077

# Keep argument validation and the choice of worker deadline grid together.
installed='original|trial|extension|holdout|arithmetic|access|transfers|arrays|records|routes|queries|lineage|strings|searches|workloads|scans|structures|grids|challenges|arrangements'
fixed='trial|extension|holdout|arithmetic|sequences|access|transfers|arrays|density|unseen'
sustained='sustained|complexity|thresholds|affine|records|routes|queries|lineage|strings|searches|workloads|scans|structures|grids|challenges|arrangements'

usage() {
    cat >&2 <<EOF
usage: $0 AONOHAKO_ROOT DURANTE_INSTALL IMAGE CPU NEW_RESULT_DIR [--toolchains | ACTION REQUESTS]
ACTION is one of
  --registered --atlas --transfer --snapshot --anchor --nonzero --oracle
  --close --cutoff --recombined --crossover --native-clocks
  --solver-pairs --solver-matrix --languages-forward --languages-reverse
  --device[-long|-clang|-window|-memory] --device-limits[-long|-clang|-window|-memory]
  --trial-installed[-GROUP]    GROUP = $installed
  --package-native --package-metered
  --density-default --density-small
  --BATCH-limits              BATCH = $fixed|$sustained
EOF
    exit 2
}

if [[ ! ${4:-} =~ ^[0-9]+$ ]] ||
   ! { [[ $# == 5 ]] || [[ $# == 6 && $6 == --toolchains ]] || [[ $# == 7 ]]; }; then
    usage
fi
cpu=$4
page_policy=
if [[ $# == 7 ]]; then
    flags=()
    capture=--capture-registered
    case $6 in
        --registered) study=worker; checker=worker_inputs ;;
        --atlas) study=atlas; checker=atlas_inputs ;;
        --transfer) study=transfer; checker=transfer_replay ;;
        --snapshot) study=snapshot; checker=snapshot_replay ;;
        --anchor) study=anchor; checker=anchor_replay ;;
        --close) study=close; checker=close_replay; capture=--capture-close ;;
        --oracle) study=oracle; checker=oracle_replay ;;
        --nonzero) study=nonzero; checker=nonzero_replay; capture=--capture-nonzero ;;
        --cutoff) study=cutoff; checker=cutoff_replay ;;
        --native-clocks) study=native-clocks; checker=transfer_replay; capture=--capture-native-clocks ;;
        --languages-forward|--languages-reverse)
            study=languages; checker=languages_replay; capture=--capture-languages=${6##*-} ;;
        --device-long|--device-clang|--device-window|--device-memory)
            study=device; checker=device; flags=("--${6#--device-}"); capture=--capture-solver-pairs ;;
        --trial-installed|--trial-installed-*)
            if [[ ! $6 =~ ^--trial-installed(-($installed))?$ ]]; then usage; fi
            study=trial-installed; checker=trial_installed; flags=(--cpu "$cpu")
            if [[ $6 != --trial-installed ]]; then flags+=(--group "${6#--trial-installed-}"); fi ;;
        --package-native|--package-metered)
            study=${6#--}; checker=trial_package; flags=(--cpu "$cpu" --kind "${6#--package-}")
            if [[ $6 == --package-native ]]; then capture=--capture-fixed; fi ;;
        --device-limits|--device-limits-long|--device-limits-clang|--device-limits-window|--device-limits-memory)
            study=device-limits; checker=device_limits; flags=(--cpu "$cpu"); capture=--capture-fixed
            if [[ $6 != --device-limits ]]; then flags+=("--${6#--device-limits-}"); fi ;;
        --solver-pairs|--solver-matrix|--device)
            study=${6#--}; checker=${study//-/_}; capture=--capture-solver-pairs ;;
        --crossover) study=crossover; checker=transfer_replay; capture=--capture-crossover ;;
        --recombined) study=recombined; checker=cutoff_replay; flags=(--recombined) ;;
        --density-default|--density-small)
            page_policy=${6#--density-}
            study=trial-limits; checker=trial_limits; flags=(--cpu "$cpu" --density)
            capture=--capture-fixed ;;
        --*-limits)
            study=trial-limits; checker=trial_limits; flags=(--cpu "$cpu")
            if [[ $6 =~ ^--($fixed)-limits$ ]]; then
                capture=--capture-fixed
            elif [[ $6 =~ ^--($sustained)-limits$ ]]; then
                capture=--capture-sustained
            else
                usage
            fi
            if [[ $6 != --trial-limits ]]; then flags+=("${6%-limits}"); fi ;;
        *) usage ;;
    esac
    requests=$(realpath "$7")
fi

worker=$(realpath "$1")
install_dir=$(realpath "$2")
image=$(docker image inspect --format '{{.Id}}' "$3")
out=$(realpath -m "$5")
cd "$(dirname "$0")/../.."
export OPENBLAS_NUM_THREADS=1
python3 -B - "$install_dir" <<'PY'
from pathlib import Path
import sys

from experiments.locality import benchmark, revision

root = Path(sys.argv[1])
paths = {"client": "lib/libdurante.so", "drrun": "dynamorio/bin64/drrun",
         "core": "dynamorio/lib64/release/libdynamorio.so"}
expected = revision.engine()
for key, path in paths.items():
    if benchmark.sha((root / path).read_bytes()) != expected[key]:
        raise SystemExit("unexpected " + key + " binary")
PY

mkdir "$out"
cp experiments/locality/long_worker.py "$out/"
if [[ $# == 7 ]]; then
    python3 -B -m "experiments.locality.$checker" "${flags[@]}" --check "$requests"
    solvers=()
    sources=()
elif [[ ${6:-} == --toolchains ]]; then
    solvers=(C17 FORTRAN2018 PASCAL GO)
    sources=(languages/counters.{c,f90,pas,go})
    mkdir "$out/languages"
    cp experiments/locality/languages/counters.{c,f90,pas,go} "$out/languages/"
    (
        cd "$out"
        gcc --version
        gfortran --version
        gcc -std=c17 -O2 -static -Wall -Wextra -Werror -o C17 languages/counters.c
        gfortran -std=f2018 -O2 -static -Wall -Wextra -Werror -o FORTRAN2018 languages/counters.f90
        fpc -O2 -oPASCAL -FE. languages/counters.pas
        CGO_ENABLED=0 GOPROXY=off go build -mod=readonly -buildvcs=false -trimpath -o GO languages/counters.go
    )
else
    solvers=(CPP20 RUST2024)
    sources=(long.cpp long.rs)
    cp experiments/locality/{long.cpp,long.rs} "$out/"
    (
        cd "$out"
        g++ --version
        rustc --version
        g++ -std=gnu++20 -O2 -static -Wall -Wextra -pedantic -o CPP20 long.cpp
        rustc --edition 2024 -O -Dwarnings -o RUST2024 long.rs
    )
fi
(
    cd "$worker"
    export CGO_ENABLED=0 GOPROXY=off
    go version
    go build -mod=readonly -buildvcs=false -trimpath \
        -tags durante_v15 -o "$out/server" ./cmd/server
)
# The unprivileged sandbox helper re-execs the server. The enclosing
# host directory remains private, with only individual files mounted.
for name in "${solvers[@]}" server; do
    chmod 755 "$out/$name"
done
opts=(
    --pull=never --rm --network none --user 0 --read-only --pids-limit 256 --memory 2g
    --cpuset-cpus "$cpu" --entrypoint /usr/bin/python3.11
    --tmpfs /tmp:rw,exec,nosuid,nodev,mode=1777,size=384m
    --tmpfs /work:rw,exec,nosuid,nodev,mode=0755,size=256m
    --mount "type=bind,src=$install_dir,dst=/opt/durante,readonly"
    -e AONOHAKO_DURANTE_RUNTIME_IMAGE="$image" -e AONOHAKO_COMPETITIVE_RUNTIME_FINGERPRINT="$image"
)
for path in /usr/bin/python3.11 /usr/lib/python3.11 /usr/lib/x86_64-linux-gnu/{libz.so.1,libexpat.so.1}; do
    opts+=(--mount "type=bind,src=$(realpath "$path"),dst=$path,readonly")
done
for name in server "${solvers[@]}" "${sources[@]}" long_worker.py; do
    opts+=(--mount "type=bind,src=$out/$name,dst=/check/$name,readonly")
done

if [[ $# == 7 ]]; then
    if [[ $study == native-clocks ]]; then
        taskset -c "$cpu" python3 -B -m experiments.locality.native_clocks --capture "$requests" \
            --archive "$out/native-clocks.json.gz" -- docker run -i "${opts[@]}" \
            --mount "type=bind,src=$requests,dst=/check/requests.jsonl.gz,readonly" \
            "$image" -I -B -S /check/long_worker.py "$capture" > "$out/native-clocks-scores.json"
        exit
    fi
    opts+=(--mount "type=bind,src=$requests,dst=/check/requests.jsonl.gz,readonly")
    if [[ -n $page_policy ]]; then
        cp experiments/locality/worker_page_policy.py "$out/page_policy.py"
        ffi=/usr/lib/x86_64-linux-gnu/libffi.so.8
        docker run "${opts[@]}" --mount "type=bind,src=$(realpath "$ffi"),dst=$ffi,readonly" \
            --mount "type=bind,src=$out/page_policy.py,dst=/check/page_policy.py,readonly" \
            "$image" -I -B -S /check/page_policy.py "$page_policy" > "$out/combined.jsonl"
        head -n 1 "$out/combined.jsonl" > "$out/page-policy.json"
        tail -n +2 "$out/combined.jsonl" > "$out/registered.jsonl"
    else
        docker run "${opts[@]}" "$image" -I -B -S /check/long_worker.py "$capture" > "$out/registered.jsonl"
    fi
    registration=()
    if [[ $study == languages || $study == close || $study == crossover || $study == solver-pairs || $study == solver-matrix || $study == device || $study == device-limits || $study == trial-limits || $study == trial-installed || $study == package-* ]]; then
        registration=(--requests "$requests")
    elif [[ $study != worker && $study != nonzero && $study != oracle ]]; then
        registration=(--reference "$requests.reference")
    fi
    packer=${study}_replay
    if [[ $study == languages ]]; then
        registration+=(--order "${6##*-}")
    elif [[ $study == device-limits || $study == trial-limits || $study == trial-installed || $study == package-* ]]; then
        packer=$checker
    elif [[ $study == recombined ]]; then
        packer=cutoff_replay
    elif [[ $study == solver-pairs || $study == solver-matrix ]]; then
        packer=$checker
    fi
    python3 -B -m "experiments.locality.$packer" "${flags[@]}" --pack "$out/registered.jsonl" "${registration[@]}" \
        --archive "$out/$study-replay.json.gz" > "$out/$study-replay-scores.json"
    exit
fi

if [[ ${6:-} == --toolchains ]]; then
    docker run "${opts[@]}" "$image" -I -B -S /check/long_worker.py --capture-toolchains > "$out/toolchains.jsonl"
    python3 -B -m experiments.locality.toolchains --pack "$out/toolchains.jsonl" \
        --binaries "$out" --archive "$out/toolchains.json.gz" > "$out/toolchains-scores.json"
    exit
fi

for archive in long-worker long-repeat; do
    docker run "${opts[@]}" "$image" -I -B -S /check/long_worker.py --capture > "$out/$archive.jsonl"
    python3 -B -m experiments.locality.long_worker --pack "$out/$archive.jsonl" \
        --binaries "$out" --archive "$out/$archive.json.gz" > "$out/$archive-scores.json"
done
python3 -B - "$out" <<'PY'
import json
from pathlib import Path
import sys

from experiments.locality import long_worker, revision

first, repeat = [revision.read(Path(sys.argv[1]) / name) for name in ("long-worker.json.gz", "long-repeat.json.gz")]
print(json.dumps(long_worker.compare(first, repeat), indent=2))
PY
