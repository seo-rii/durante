# Estimating contest CPU time from loop counts in an executable

Pricing a frequently executed branch brought all six new binary-knapsack cases within 20% of native CPU on each of two pinned AMD Milan guests. The previous per-executable cycles-and-bytes fit reached four of six. The probe found the branch without source or debug information. Across three previously calibrated executables the registered two-feature model reached **17/18 on each boot**, compared with **15/18** for work alone. Training on *other* executables and adding total visits reached **15/18** on both boots, the same count as its control. [Frozen scoring rules](protocol.md) · [Per-case samples, coefficients and errors](results.json)

| Historical calibration and features | Within ±20%, first / second | Median absolute error, first / second | Maximum absolute error, first / second |
|---|---:|---:|---:|
| Known executable, cycles-and-bytes work | 15/18 · 15/18 | 5.12% · 8.16% | 46.91% · 45.81% |
| Known executable, work and hottest branch | 17/18 · 17/18 | 4.21% · 3.49% | 36.94% · 43.95% |
| Known executable, hottest branch alone | 17/18 · 16/18 | 4.04% · 4.35% | 37.02% · 44.04% |
| Other executables, work alone | 15/18 · 15/18 | 10.34% · 13.36% | 42.18% · 40.98% |
| Other executables, work and total visits | 15/18 · 15/18 | 10.83% · 9.50% | 42.18% · 40.98% |
| Shared 34-cell cycles-and-bytes model | 15/18 · 13/18 | 7.42% · 5.86% | 39.17% · 37.91% |
| Source-derived iterations, bundles only | 6/6 · 6/6 | 4.98% · 2.61% | 13.10% · 8.08% |

## What each executable contributed

The same three sites were selected on both boots, using only the 26 historical inputs paired with their executable. Selection sums the number of times each backward conditional branch executes, including the final fall-through. Each of the 18 held-out cells combines one of six new inputs with an executable from this problem. [Registration before timing](https://github.com/seo-rii/durante/commit/623e885a6932108ebd9dfbdaaa8540a97bfa605d)

| Executable | Historical cells | Selected module offset | Work alone, first / second | Work and hottest branch, first / second | Feature assigned a positive price |
|---|---:|---:|---:|---:|---|
| Binary bundles | 11 | 16830 | 4/6 · 4/6 | 6/6 · 6/6 | Branch visits |
| Breadth-first frontier | 4 | 16013 | 5/6 · 5/6 | 5/6 · 5/6 | Cycles-and-bytes work |
| Residue shortest paths | 11 | 17887 | 6/6 · 6/6 | 6/6 · 6/6 | Cycles-and-bytes work |

For bundles, offset 16830 was executed exactly once per amount-loop iteration across all 11 old and six new inputs. The historical fit prices it at 0.66275 ns per visit plus a 1.322 ms process intercept. For the large modular inventory, the work-only estimate was **18.837 ms**. The branch estimate was **33.950 ms**, against native medians of **35.480 and 34.760 ms**. A changed denomination mix can change the work done inside a visit. The visit count still predicted these six inputs more closely than the work-only clock under the registered tolerance.

For frontier, the biggest miss was the small modular input. The fitted estimate of **2.785 ms** exceeded native medians of **2.034 and 1.935 ms**. The four historical native medians for this binary spanned **5.079–12.888 ms**, and its fitted work-only intercept was already **2.381 ms**. Even zero variable work at that intercept would exceed both observed medians. This limits extrapolation to short executions. These data support choosing among counters for a calibrated executable; the comparison with other executables gives no increase in overall coverage. [Previous coin solver measurements](../contest_coin_transfer/README.md)

## Repeatability and measurement cost

All 44 solver/input histograms matched across boots, and both within-boot repetitions matched for every fresh input. The second boot's native medians ranged from 0.907× to 0.986× the first boot's. Across the 18 cells, the median ratio of histogram-launch CPU to native CPU was **8.65× and 8.64×**. The corresponding ratios for the combined cycles/bytes probe were **53.18× and 55.28×**. For bundles, the histogram cost **3.36× and 3.41×** native CPU. Each ratio includes the instrumented process startup. The study collected the two sets of features in separate launches. For the three fitted binaries, zero coefficients allow the final forecasts to be computed with one of those launches. The probe covers uninterrupted single-threaded static contest programs on Linux x86-64. The public judge's v13 observation exposes the cycles and bytes; the standalone probe supplies the branch counts.

## Reproduce

From the repository root, the replay reads both evidence archives and checks the registered inputs, 376 launches, live pages, terminal records, all 124 histograms, and cloud cleanup receipts. The optional archive checks require the previous coin payload and a rebuilt Release probe. Configure the build with the registered DynamoRIO 11.3 SDK and runtime.

```sh
PYTHONPATH=. python3 -B -m unittest discover -s experiments/contest_loop_clock
python3 -B experiments/contest_loop_clock/replay.py
cmake -S experiments/contest_loop_clock -B /tmp/durante-loop-build \
  -DCMAKE_BUILD_TYPE=Release -DDynamoRIO_DIR=/path/to/DynamoRIO/cmake \
  -DDURANTE_TEST_DRRUN=/path/to/drrun
cmake --build /tmp/durante-loop-build
ctest --test-dir /tmp/durante-loop-build --output-on-failure
python3 -B experiments/contest_loop_clock/replay.py --payload /path/to/loops.tar.gz \
  --previous-payload /path/to/coins.tar.gz --client /tmp/durante-loop-build/libloop_profile.so
```
