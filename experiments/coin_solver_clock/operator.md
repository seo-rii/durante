# Diagnose an ordinary minimum-coin submission

Supply the compiled submission and an ordinary input. The command identifies the executable by SHA-256 and estimates uninstrumented CPU time on one AMD Milan hardware thread. It recognizes three static C++ solutions to the same problem. A supported submission runs once under the registered x86-64-v2 histogram client. The solver, runtime and client used in that process are verified private copies.

```sh
python3 -B experiments/coin_solver_clock/estimate_input.py \
  --executable submission --registered-files /path/to/registered --stdin case.txt
```

Use `--stdin -` for a pipe. The registered directory supplies the four files under `runtime/dynamorio/` and `profile/libloop_profile.so` from the contest-loop study. The caller supplies the solver separately under any filename. The two dynamic-programming executable hashes can be reproduced with Debian Bookworm g++ 12.2, the shared header and the competition sources. [Runtime and profiler recovery](../frontier_fill_clock/README.md#recover-the-six-registered-binaries) · [DP sources, flags and ELF identities](https://github.com/seo-rii/aonohako/blob/da453634c8ae79b5df488d6f6fad2306f6c0aaec/docs/durante/gce-v13-coin-pilot/solver-build.json)

| Solver | Primary estimate in `forecast_ns` | Counted branches (decimal offsets in its ELF) |
| --- | --- | --- |
| Binary-bundle knapsack | Per-executable intercept plus price per visit | 16830, descending amount iteration |
| Residue shortest paths | Per-executable intercept plus price per visit | 17887, historical hottest branch |
| Breadth-first frontier | Fill interpolation plus queue and rejected-neighbor work | 16013, 919126 and 16027 |

All primary and comparison forecasts are diagnostics. For each known executable, `hot_only_forecast_ns` is the previous estimator using only its historical hottest branch. `hot_only_range` and `hot_only_support` describe the training visits for that comparator. With no visits, the DP equations still return their intercepts and report `below_historical_range`. For frontier, `fill_range` describes the calibration of memory initialization. A fill outside that interval leaves the primary forecast null with `state: "outside_fill_range"`, while the hot-only comparator is available. Interpolation within the interval can still have large timing errors. [Historical fits](../contest_loop_clock/README.md) · [Frontier calibration](../frontier_locality_clock/single_pass/README.md)

The residue solver can switch from its heap search to an ascending dynamic-programming loop. Offset 17532 counts this loop's iterations. It had zero visits in the eleven original training inputs and six previous validation inputs. A positive count therefore sets `fallback_support: "unobserved_path"`. The separately labeled `transfer_forecast_ns` adds the **binary-bundle** historical price per iteration to the residue hot-only estimate for each observed fallback visit. This compares a price across different loop implementations. Its accuracy requires independent measurements on inputs that actually enter the fallback. [Frozen prices and source identities](model-v1.json)

An unknown digest returns `state: "unsupported_executable"` with null estimates. It exits before loading the runtime, consuming the input stream or launching the file. A failed supported solver, changed runtime file or incomplete profile returns an error. Successful receipts identify the executable, input, output, CPUID profile, observer and price sources. The original frontier commands remain available for reproducing their published receipts.

To exercise the operator on all three real binaries, provide the registered runtime and place the expected files at `bin/bundles`, `bin/residue` and `bin/frontier` in the test fixture. The CLI itself also accepts a directory containing just the runtime and observer. The tests check the known coefficients and support against the archived primary histograms, compare frontier with its earlier operator and run all three binaries under the same submission filename. [Tests](test_estimate_input.py)

```sh
DURANTE_COIN_SOLVER_REGISTERED=/path/to/complete-test-fixture \
  python3 -B -m unittest experiments.coin_solver_clock.test_estimate_input
```
