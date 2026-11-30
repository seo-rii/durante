# Timing three minimum-coin solvers on identical inputs

The one-pass estimator priced all 36 executable/input pairs. Its native CPU estimate was within ±20% of the median for **33/36 on each of two pinned AMD Milan boots**. It reached 12/12 for BFS, 12/12 for binary-bundle knapsack and 9/12 for the residue solver on each boot. The three misses were all ordinary, solvable inputs that triggered a loop absent from the residue solver's training data. [Operator](operator.md) · [36 forecasts frozen before measurement](forecasts.json) · [Methods and decision rules](protocol.md)

| Observation | First boot | Second boot |
| --- | ---: | ---: |
| Selected model within ±20% | 33/36 | 33/36 |
| Historical hot-branch comparator within ±20% | 26/36 | 26/36 |
| Median absolute percentage error, selected | 6.81% | 7.87% |
| Worst absolute percentage error, selected | 79.12% | 79.72% |
| Correct median ordering among all three solver pairs per input | 30/36 | 28/36 |
| Correct ordering among disjoint native sample ranges | 25/27 | 25/28 |
| Correct side of forecast-derived budget among unanimous native samples | 35/35 | 36/36 |
| Cells with native samples on both sides of that budget | 1 | 0 |
| Median histogram CPU / native CPU across cells | 14.93× | 14.94× |

All other residue inputs either avoided its fallback or exited during preprocessing. On those nine the unchanged estimator met the tolerance both times. Repricing the fallback with the historical price of another executable's amount loop brought one of the three missed cells within tolerance on each boot. Both hosts reversed the predicted relative speed of BFS and the residue solver for the two larger fallback inputs, even though their native sample ranges were disjoint.

| Fallback scale | Amount-loop visits | Original estimate (ms) | Transfer estimate (ms) | First native median (ms) | Second native median (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 1,075,692 | 1.428 | 2.141 | 2.544 | 2.581 |
| 3 | 3,227,168 | 1.613 | 3.752 | 5.218 | 5.302 |
| 7 | 7,530,120 | 1.984 | 6.974 | 9.498 | 9.780 |

The public operator's input, output and counter receipts matched all 144 full histograms across the two boots. The 504 native samples supply the reference. The budget comparison uses the midpoint of predictions rounded to whole milliseconds and compares it to the seven native samples. There were no actual TLE requests in this experiment. The prices apply to these three exact executables, the registered profiler and a single Milan hardware thread. The measured histogram overhead matters if this diagnostic is used on the judging path.

Run the standard-library replay to verify the source-derived inputs, registration, host receipts, individual wait4 results, all loop profiles and the frozen forecasts. The optional arguments also check or reconstruct the measured guest package. [Raw evidence](evidence) · [Per-cell errors, orderings and budgets](results.json)

```sh
python3 -B experiments/coin_solver_clock/replay.py
python3 -B experiments/coin_solver_clock/replay.py --payload /path/to/panel.tar.gz --registered-files /path/to/registered
```
