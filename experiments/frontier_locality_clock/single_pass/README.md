# Estimate CPU time from one targeted frontier run

The single-pass client counts two branches and one byte load in the registered minimum-coin BFS executable. Its JSON gives the usual fill-interpolation estimate in nanoseconds and the raw queue visits, fill visits, visited-array reads and shadow cache misses. The reference is one AMD Milan hardware thread. These estimates are diagnostic.

## Build and use

Use Linux x86-64, Python 3.11 or later, an executable temporary directory, the DynamoRIO 11.3.0-1 SDK and GCC 12.2 on Debian Bookworm. The operator verifies private copies of the six original files and the supplied single-pass client. Existing study payloads supply the solver, original histogram client and runtime. [Registered binary reproduction](../../frontier_fill_clock/README.md#recover-the-six-registered-binaries)

```sh
sdk="$PWD/toolkit/sdk/DynamoRIO-Linux-11.3.0-1"
cmake -S experiments/frontier_locality_clock/single_pass -B build/frontier-single-pass \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=gcc-12 -DDynamoRIO_DIR="$sdk/cmake"
cmake --build build/frontier-single-pass --target frontier_single_pass -j2
client="$PWD/build/frontier-single-pass/libfrontier_single_pass.so"
printf '%s  %s\n' c9beaa0f733599f929f7d1c6c53913a62d2d26eca90981861a793b5a8a32ffb8 "$client" | sha256sum -c -
python3 -B experiments/frontier_locality_clock/estimate_input.py \
  --registered-files frontier-runtime --client "$client" --stdin contest-input.txt
```

Use `--stdin -` for a pipe. For target `350001` and denominations `350001 1 7 31 127 511`, one launch records 6 queue visits, 5,485 fill visits, 6 visited-byte reads and 4 shadow misses. The baseline forecast is 1,399,067 ns after rounding. A fill count outside the calibrated interval of 18 to 148,497 produces `state: "outside_fill_range"` and a null estimate. Mismatched binaries, failed solvers and incomplete reports exit with an error.

Pass `--locality-comparisons` to add the four frozen estimates under `comparison_forecasts_ns`. The names are `fill_interpolation`, `refit_queue`, `bounds_rejections` and `visited_misses`. The last two use the number of rejected neighbor candidates and the simulated miss count, respectively. A fill outside the interval produces null for all four. Each mode reads the same 1,892-byte model, verifies its digest and source identities and reports `forecast_model_sha256`. The test suite rederives the model from the historical trials. [Frozen model](model-v1.json) · [Model definitions and calibration](../score.py)

The bounds-only command uses the six original registered files and runs the original histogram client. It subtracts the branch visits at offset 16027 from the queue visits at offset 16013. Its rejection-adjusted estimate appears at `comparison_forecasts_ns.bounds_rejections`. Both modes identify the original fill-interpolation estimate with `forecast_method: "fill_interpolation"` and return it at `forecast_ns`. The `observer_sha256` field identifies the client that ran. The bounds-only mode is available before building the single-pass client.

```sh
python3 -B experiments/frontier_locality_clock/estimate_input.py \
  --registered-files frontier-runtime --stdin contest-input.txt --bounds-comparison
```

## Counter equivalence

Across six inputs on two CPU-pinned AMD Milan Compute Engine guests, the separate histogram and locality runs together consumed **2.032× and 2.028×** the CPU time of the single-pass client. These are medians of the six per-input ratios, using five runs per mode and input. The single-pass client itself consumed **7.52× and 7.71×** native CPU at the median. These measurements cover the instrumented child process including runtime startup. CLI file verification and model loading are outside the timed process. [Benchmark protocol](benchmark/protocol.md) · [Per-input CPU measurements](benchmark/results.json)

The client verifies byte signatures at queue branch offset 16013, fill branch offset 919126 and visited-load offset 16024 before accepting any input. It counts each evaluation of both conditional branches with flag-preserving instructions. The visited-byte access updates a cold, direct-mapped 512-set shadow with 64-byte lines using the address's offset within the visited array. This models one instruction's accesses. The binary, runtime, CPUID profile, process and thread restrictions are the same as the two reference collectors. [Combined client](../client.c) · [Branch counters](loops.h)

With a registered directory that also contains `profile/libloop_profile.so` and `profile/libfrontier_locality.so`, run the differential tests below. They compare the three collectors on 28 historical and 18 holdout inputs, as well as all four frozen forecasts on the holdout set. Additional cases cover an ordinary unregistered input, out-of-range fill, changed binary signatures and failed solver input. [Test cases](../test_estimate_input.py) · [Registered forecasts](../predictions.json)

```sh
cmake -S experiments/frontier_locality_clock/single_pass -B build/frontier-single-pass \
  -DDURANTE_FRONTIER_REGISTERED="$PWD/frontier-runtime"
ctest --test-dir build/frontier-single-pass --output-on-failure
```
