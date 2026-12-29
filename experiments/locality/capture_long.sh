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
  --window-limits --grid-recheck --report-recheck --ready-windows --ready-owner-windows --ready-checked-windows
  --ready-reuse[-native] --ready-links-grid[-native] --ready-routing-sum[-native] --ready-owner-span[-native]
  --ready-ids-steps[-native] --ready-join-pairs[-native] --ready-join-windows
  --ready-price-flow[-native] --ready-price-windows
  --ready-depot-zone[-native] --ready-depot-windows
  --ready-badge-aisle[-native] --ready-badge-windows
  --ready-stamp-queue[-native] --ready-stamp-windows
  --v15r1-GROUP                GROUP = native|unseen|prospective[-native]|branches[-native]|xornearest[-native]|changes[-native]|keyslots[-native]|updates[-native]|operands[-native]|compute[-native]|reuse[-native]|$installed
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
worker_tag=durante_v15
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
        --window-limits|--grid-recheck|--report-recheck|--ready-windows|--ready-owner-windows|\
        --ready-checked-windows|--ready-join-windows|--ready-price-windows|--ready-depot-windows|\
        --ready-badge-windows|--ready-stamp-windows)
            study=${6#--}; checker=trial_window_replay; flags=(--cpu "$cpu")
            if [[ $study == grid-recheck ]]; then checker=trial_grid_recheck; fi
            if [[ $study == report-recheck ]]; then checker=trial_report_recheck; fi
            if [[ $study == ready-windows ]]; then checker=trial_ready_windows; fi
            if [[ $study == ready-owner-windows ]]; then checker=trial_owner_windows; fi
            if [[ $study == ready-checked-windows ]]; then checker=trial_checked_windows; fi
            if [[ $study == ready-join-windows ]]; then checker=trial_join_windows; fi
            if [[ $study == ready-price-windows ]]; then checker=trial_price_windows; fi
            if [[ $study == ready-depot-windows ]]; then checker=trial_depot_windows; fi
            if [[ $study == ready-badge-windows ]]; then checker=trial_badge_windows; fi
            if [[ $study == ready-stamp-windows ]]; then checker=trial_stamp_windows; fi
            worker_tag=durante_v15r1; capture=--capture-windows ;;
        --ready-reuse|--ready-reuse-native|--ready-links-grid|--ready-links-grid-native|\
        --ready-routing-sum|--ready-routing-sum-native|--ready-owner-span|--ready-owner-span-native|\
        --ready-ids-steps|--ready-ids-steps-native|--ready-join-pairs|--ready-join-pairs-native|\
        --ready-price-flow|--ready-price-flow-native|--ready-depot-zone|--ready-depot-zone-native|\
        --ready-badge-aisle|--ready-badge-aisle-native|--ready-stamp-queue|--ready-stamp-queue-native)
            worker_tag=durante_v15r1
            study=${6#--}; checker=trial_ready; flags=(--cpu "$cpu" --group "${6#--ready-}")
            if [[ $6 == *-native ]]; then capture=--capture-fixed; else capture=--capture-alternating; fi ;;
        --v15r1-*)
            if [[ ! $6 =~ ^--v15r1-(native|unseen|(prospective|branches|xornearest|changes|keyslots|updates|operands|compute|reuse)(-native)?|$installed)$ ]]; then usage; fi
            worker_tag=durante_v15r1
            study=${6#--}; checker=trial_v15r1; flags=(--cpu "$cpu" --group "${6#--v15r1-}")
            if [[ $6 == *-native ]]; then capture=--capture-fixed; else capture=--capture-alternating; fi ;;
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

# The ready schedules share one server even when their archive formats differ.
server_family=v15r1
if [[ ${study:-} == ready-* ]]; then server_family=ready; fi
worker=$(realpath "$1")
install_dir=$(realpath "$2")
image=$(docker image inspect --format '{{.Id}}' "$3")
out=$(realpath -m "$5")
cd "$(dirname "$0")/../.."
export OPENBLAS_NUM_THREADS=1
python3 -B - "$install_dir" "$worker_tag" <<'PY'
from pathlib import Path
import sys

from experiments.locality import benchmark, default_model as model, revision

root = Path(sys.argv[1])
paths = {"client": "lib/libdurante.so", "drrun": "dynamorio/bin64/drrun",
         "core": "dynamorio/lib64/release/libdynamorio.so"}
expected = revision.engine()
if sys.argv[2] == "durante_v15r1":
    expected.update(client=model.R1_CLIENT, core=model.R1_CORE)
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
        -tags "$worker_tag" -o "$out/server" ./cmd/server
)
# The unprivileged sandbox helper re-execs the server. The enclosing
# host directory remains private, with only individual files mounted.
if [[ $worker_tag == durante_v15r1 ]]; then
    python3 -B - "$out/server" "$server_family" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

if sys.argv[2] == "ready":
    from experiments.locality.trial_ready import SERVER
elif sys.argv[2] == "v15r1":
    from experiments.locality.trial_v15r1 import SERVER
else:
    raise SystemExit("unknown worker server family")

if sha256(Path(sys.argv[1]).read_bytes()).hexdigest() != SERVER:
    raise SystemExit("unexpected v15r1 server")
PY
fi
for name in "${solvers[@]}" server; do
    chmod 755 "$out/$name"
done
opts=(
    --pull=never --rm --network none --user 0 --read-only --pids-limit 256 --memory 2g
    --cpuset-cpus "$cpu" --entrypoint /usr/bin/python3.11
    --mount "type=bind,src=$install_dir,dst=/opt/durante,readonly"
    -e AONOHAKO_DURANTE_RUNTIME_IMAGE="$image" -e AONOHAKO_COMPETITIVE_RUNTIME_FINGERPRINT="$image"
)
if [[ ${DURANTE_CAPTURE_STORAGE:-} == disk ]]; then
    # Keep both writable directories inside this capture's new private directory.
    # The worker still enforces its 256 MiB work root budget.
    mkdir -m 1777 "$out/tmp"
    mkdir -m 0755 "$out/work"
    opts+=(--ipc=none
           --mount "type=bind,src=$out/tmp,dst=/tmp"
           --mount "type=bind,src=$out/work,dst=/work")
elif [[ -z ${DURANTE_CAPTURE_STORAGE:-} ]]; then
    opts+=(--tmpfs /tmp:rw,exec,nosuid,nodev,mode=1777,size=384m
           --tmpfs /work:rw,exec,nosuid,nodev,mode=0755,size=256m)
else
    echo "unknown capture storage" >&2
    exit 2
fi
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
    packer=${study}_replay
    registration=(--reference "$requests.reference")
    case $study in
        worker|nonzero|oracle) registration=() ;;
        languages) registration=(--requests "$requests" --order "${6##*-}") ;;
        close|crossover|device) registration=(--requests "$requests") ;;
        device-limits|window-limits|grid-recheck|report-recheck|trial-limits|trial-installed|package-*|v15r1-*|ready-*|solver-pairs|solver-matrix)
            registration=(--requests "$requests")
            packer=$checker ;;
        recombined) packer=cutoff_replay ;;
    esac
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
