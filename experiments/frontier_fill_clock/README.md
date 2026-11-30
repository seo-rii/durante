# Estimating a frontier solver’s initialization cost from a second branch

Pricing queue and fill-loop visits from one histogram put **10/12** held-out input cases within ±20% of native CPU on the first Milan guest and **10/12** on the second. All twelve inputs fell within the historical interpolation range. The previously calibrated affine queue-and-array model reached 8/12 on each boot. Four new coin inventories were each run at three sizes. The sites, prices and five control times were frozen before these measurements. [Registered comparison](protocol.md) · [All sample times and forecasts](results.json)

| Forecast | Within ±20%, first / second | Median absolute error | Maximum absolute error |
|---|---:|---:|---:|
| Original queue visits | 5/12 · 5/12 | 31.54% / 29.95% | 58.05% / 59.43% |
| Previously calibrated queue visits and array length | 8/12 · 8/12 | 15.57% / 12.81% | 34.58% / 31.37% |
| Queue and measured fill-loop visits, interpolated | 10/12 · 10/12 | 13.98% / 12.61% | 30.78% / 25.94% |
| Queue visits and parsed array length, interpolated | 10/12 · 10/12 | 13.98% / 12.61% | 30.78% / 25.94% |

## What the second site measures

The site with the largest count increase between two earlier direct searches was module offset 919126. Its loop writes four 16-byte vectors per iteration. Offset 16013 counts visits to the queue’s coin loop. Both counts come from the same complete report of the registered executable. The measured initialization curve uses five historical native medians with the cost of the queue visits subtracted. All twelve new inputs were priced between those controls. [Raw enrollment controls](../frontier_short_clock/evidence/primary/guest.tar.gz) · [Interpolation and range check](score.py)

| Held-out family | Queue visits at each size | Fill model within ±20%, first / second | Native CPU at largest size, first / second | Fill forecast at largest size |
|---|---:|---:|---:|---:|
| compact | 1,177,320 | 3/3 · 3/3 | 6.341 / 6.079 ms | 5.199 ms |
| lattice | 9,678 | 3/3 · 3/3 | 3.619 / 3.448 ms | 2.960 ms |
| scattered | 1,125,438 | 1/3 · 1/3 | 7.368 / 6.886 ms | 5.100 ms |
| two-coin | 156 | 3/3 · 3/3 | 3.421 / 3.427 ms | 2.942 ms |

The three sizes produced **9,232, 46,095, 119,821** fill-site visits in every family on each boot. The difference between interpolation by measured visits and interpolation by the parsed array length was under 4 ns on this panel. The two forecasts can therefore be compared directly even though only the length-based comparator reads the target. Selecting and pricing these sites still requires the same executable and historical native controls.

At the largest size, scattered had 1,125,438 queue visits and compact had 1,177,320. Both had the same fill count, yet scattered consumed more native CPU on both boots. Its estimate was 5.100 ms against 7.368 and 6.886 ms. At the two smaller sizes every one of the nine scattered timings exceeded the slowest compact run on both boots. The large-size ranges overlapped. These counters leave a difference in work per queue visit unresolved.

## Cost and reproduction

Each guest ran 108 native and 24 instrumented processes pinned to CPU 1 with SMT disabled. The median across inputs of histogram CPU divided by native CPU was 8.30× and 8.43×. All answers matched the independent oracle. Both instances and boot disks returned HTTP 404 after deletion, and the temporary SSH keys were removed. [First guest and deletion receipts](evidence/primary/cloud.json) · [Second guest](evidence/repeat/cloud.json) · [Frozen commit](https://github.com/seo-rii/durante/commit/71ae46bd8ca82fc6c89ab686c8d051d49de73b1f)

Run from the repository root. The optional package check uses the same registered frontier ELF, DynamoRIO runtime and profile client as the prior study. Its registration fixes the ELF, runtime and profile library hashes. [Runtime and probe reproduction](../frontier_short_clock/README.md)

```sh
PYTHONPATH=. python3 -B -m unittest discover -s experiments/frontier_fill_clock
python3 -B experiments/frontier_fill_clock/replay.py
python3 -B experiments/frontier_fill_clock/replay.py --payload /path/to/fill.tar.gz \
  --registered-files /path/to/registered-files
```

## Estimate a new input for the registered frontier program

On Linux x86-64, supply the registered runtime and any ordinary minimum-coin input for the calibrated executable. The tool runs the same static solver once under the loop profiler and prices its two observed branch counts. Neither the input hash nor the expected answer needs to appear in a study. The reference time is the CPU time of an uninstrumented run on the calibrated AMD Milan host.

From the repository root, use Python 3.11 or later and an executable temporary directory. Operators with a retained fill-study payload can verify and unpack it in a fresh directory. The instructions below can also build the six files from public sources, including the patched runtime.

```sh
printf '%s  %s\n' 303cb81e8f25c4698c977fc20bceaea32bce951dcc5bbfbdc9e39fa9a06f7fd6 /path/to/fill.tar.gz | sha256sum -c -
mkdir frontier-runtime
tar -xzf /path/to/fill.tar.gz -C frontier-runtime
python3 -B experiments/frontier_fill_clock/estimate_input.py \
  --registered-files frontier-runtime --stdin contest-input.txt
```

Use `--stdin -` to read a pipe. The JSON includes the executable, input, output and calibration hashes, the measured visits to each site, and `forecast_ns`. For example, an unregistered input with target 350001 and denominations `350001 1 7 31 127 511` reaches the answer in one BFS step. For a fill count outside the bracketed controls, the tool reports `state: "outside_fill_range"` and `forecast_ns: null`. A failed program, incomplete report or mismatched binary exits with an error. A successful estimate is diagnostic. In-range fills can still miss the 20% timing target, as the scattered cases above demonstrate.

The operator smoke tests include all twelve archived input forecasts, an unregistered input, and error and out-of-range cases. Set `DURANTE_FRONTIER_REGISTERED_FILES` to the directory above to exercise the real executable during the tests.

The optional `--bounds-comparison` flag estimates rejected-neighbor cost from the same histogram. The additional estimate appears under `comparison_forecasts_ns.bounds_rejections`. A separate targeted client can also measure visited-array misses in the same launch. [Commands and counter definitions](../frontier_locality_clock/single_pass/README.md)

```sh
DURANTE_FRONTIER_REGISTERED_FILES="$PWD/frontier-runtime" PYTHONPATH=. \
  python3 -B -m unittest discover -s experiments/frontier_fill_clock
```

### Recover the six registered binaries

Use a fresh Durante checkout on Debian Bookworm x86-64 with GCC and G++ 12.2.0 (`12.2.0-14+deb12u1`), the static C++ and libc development libraries, CMake, `curl` and `patch`. Recovering a core from an existing worker image also requires `squashfs-tools`. The stock SDK supplies `drrun`, `libdrmgr.so`, `libdrpreload.so` and the headers required to build the profiler. The fetcher verifies the SHA-256 of the official 11.3.0-1 release before extracting the SDK. The solver comes from the historical Aonohako submission. [SDK release](https://github.com/DynamoRIO/dynamorio/releases/download/release_11.3.0-1/DynamoRIO-Linux-11.3.0.tar.gz) · [Pinned SDK hash](../../toolkit/sdk.lock.json) · [Solver source and build flags](https://github.com/seo-rii/aonohako/blob/3d9c9a4d41841df58b2557fc902bc61f79480817/docs/durante/gce-v13-coin-live/prepare.py)

```sh
set -eu
out="$PWD/frontier-runtime"
work=$(mktemp -d)
mkdir "$out"
mkdir -p "$out/bin" "$out/profile"
python3 -B toolkit/fetch_sdk.py --upstream-only
sdk="$PWD/toolkit/sdk/DynamoRIO-Linux-11.3.0-1"
for f in bin64/drrun ext/lib64/release/libdrmgr.so lib64/release/libdrpreload.so; do
  install -D "$sdk/$f" "$out/runtime/dynamorio/$f"
done
cmake -S experiments/contest_loop_clock -B "$work/probe" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=gcc-12 -DDynamoRIO_DIR="$sdk/cmake"
cmake --build "$work/probe" --target loop_profile -j2
install "$work/probe/libloop_profile.so" "$out/profile/libloop_profile.so"
curl -fsSL https://raw.githubusercontent.com/seo-rii/aonohako/3d9c9a4d41841df58b2557fc902bc61f79480817/docs/durante/gce-v13-coin-live/frontier.cpp -o "$work/frontier.cpp"
printf '%s  %s\n' e74b1cb31c348e53c7cc7dfd617667b0c9e7a7c437edbb4f538e45cdbd1ec6bc "$work/frontier.cpp" | sha256sum -c -
g++-12 -std=c++20 -O2 -pipe -static -s -Wl,--build-id=none "$work/frontier.cpp" -o "$out/bin/frontier"
```

The sixth file, `libdynamorio.so`, is the patched core from the Aonohako v13 worker. To build it from public sources, use Bookworm CMake 3.25.1 and binutils 2.40 in a fresh builder. The core embeds the original source directory, build time and debug-file checksum. The helper recreates those inputs, requires `/var/tmp/durante13` to be absent, checks all three downloads, and verifies the resulting core and debug file against their registered hashes. [Historical runtime recipe](https://github.com/seo-rii/durante/blob/6b4d74f248235f8f616aa5b8e151ca0db5a029de/toolkit/build_runtime.py)

```sh
sh experiments/frontier_fill_clock/rebuild_v13_core.sh
core_dir=/var/tmp/durante13/source/toolkit/.sdk/runtime/runtime-build-sfq4rnk7/build-release/lib64/release
install "$core_dir/libdynamorio.so" "$out/runtime/dynamorio/lib64/release/libdynamorio.so"
```

Alternatively, extract the same core from an operator-supplied v13 SquashFS image. The paired-reference archive contains this image as `runtime.squashfs`. Verify the image before extracting its core. [Worker image and core hashes](https://github.com/seo-rii/aonohako/blob/3d9c9a4d41841df58b2557fc902bc61f79480817/docs/durante/gce-v13-judge-transfer/evidence/builder.json) · [Paired-reference archive registration](https://github.com/seo-rii/aonohako/blob/3d9c9a4d41841df58b2557fc902bc61f79480817/docs/durante/gce-v13-paired-reference/registration.json) · [Patched runtime source and compiler recipe](https://github.com/seo-rii/durante/tree/6b4d74f248235f8f616aa5b8e151ca0db5a029de/toolkit)

```sh
image=/path/to/v13.squashfs
printf '%s  %s\n' 5ebf65c242036f85ea8873926aa9e8721fa22cd8d0d3394dd32309e09354a3d2 "$image" | sha256sum -c -
core="$out/runtime/dynamorio/lib64/release/libdynamorio.so"
unsquashfs -cat "$image" dynamorio/lib64/release/libdynamorio.so > "$core"
printf '%s  %s\n' 621b4ac63d0b2641574e42dba1cbd0bf71f4ec102d22fe1a2cc5305405ff6b0f "$core" | sha256sum -c -
```

Run the operator tests against all six assembled files, including equality with the archived forecasts.

```sh
DURANTE_FRONTIER_REGISTERED_FILES="$out" PYTHONPATH=. python3 -B -m unittest discover -s experiments/frontier_fill_clock
```
