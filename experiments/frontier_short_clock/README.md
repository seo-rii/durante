# Measuring short BFS runs at three array sizes

The frontier solver executed its search branch six times on each direct-hit input, yet growing its visited array from 262,140 to 8,388,449 bytes raised native CPU from about 1.35 ms to about 3 ms on both guests. Keeping the old visit price and changing only startup cost cannot capture that difference. The historical model charging a constant price per allocated byte also missed: it predicted a 7.390 ms increase for each family. The observed increases ranged from **1.520 to 2.044 ms** across four families and both boots. [Frozen design](protocol.md) · [Native samples, histograms and forecasts](results.json)

| Model | Within ±20%, first / second | Median absolute error | Largest absolute error |
|---|---:|---:|---:|
| Historical fit, search branch alone | 6/12 · 7/12 | 19.28% · 17.69% | 77.43% · 77.93% |
| Shared intercept, search branch alone | 5/12 · 5/12 | 34.03% · 32.98% | 56.58% · 55.11% |
| Shared intercept, search branch and array length | 6/12 · 6/12 | 26.24% · 28.47% | 210.38% · 208.99% |
| Four extra anchors, search branch alone | 5/12 · 5/12 | 30.23% · 29.80% | 50.01% · 48.52% |
| Four extra anchors, search branch and array length | 8/12 · 9/12 | 12.77% · 12.47% | 31.88% · 30.54% |

The first three models used the same four historical frontier cases. Fixing the shared startup intercept and adding allocation reached only 6/12 on each boot. Including four new designated calibration inputs lowered the fitted allocation price from 0.909 ns/byte to **0.265 and 0.254 ns/byte**, and the resulting model reached 8/12 and 9/12. Its largest errors still exceeded 30%. No holdout native times entered these fits.

## Equal visit counts at different sizes

| Coin family | Search branch visits | 262,140 bytes, ms | 2,097,113 bytes, ms | 8,388,449 bytes, ms |
|---|---:|---:|---:|---:|
| direct | 6 | 1.353 · 1.350 | 2.315 · 2.310 | 3.023 · 2.924 |
| sparse | 11,466 | 1.367 · 1.359 | 2.366 · 2.320 | 2.887 · 2.900 |
| mixed | 687,738 | 3.180 · 3.097 | 4.552 · 4.425 | 5.180 · 5.141 |
| dense | 1,572,282 | 3.899 · 3.923 | 5.082 · 4.996 | 5.837 · 5.802 |

Each pair gives the first and second guest's native medians over nine runs. Multiplying the target and every denomination preserves the BFS queue order and the mathematical answer. It also changes the address spacing between reachable amounts. Array initialization and subsequent access costs can both contribute to the difference. The complete profiles agreed on every repetition for a given input and across both guests. All 352 runs returned the registered output. Median launch CPU with the full histogram, relative to native CPU, was **9.96× and 10.02×**. [Input generator and oracle](corpus.py) · [Registered binaries and schedule](registration.json)

Even the extremes of the native repetitions rule out a visits-only prediction within ±20% everywhere. On the first guest, the slowest sparse run at scale 1 took 1.472 ms and the fastest at scale 32 took 2.746 ms with identical search-branch counts. Any single prediction for those two groups incurs a relative error of at least (2.746 − 1.472) / (2.746 + 1.472) = 30.20% on one side. On the second guest, the corresponding direct-hit bound was 30.94%. This is a bound for models using the search-branch count as their sole input.

## Replay

Run from the repository root. The replay checks both ordered trial journals, the full profiles, the pinned execution environment, the input and answer hashes, and deletion of both VM instances, boot disks and temporary keys. The optional full package check takes a directory containing the six registered binaries at their archived paths plus the exact guest payload. [Preregistration before GCE timing](https://github.com/seo-rii/durante/commit/ffe7117907041037b69126ded2d9f5e2d4c2a7b8)

```sh
PYTHONPATH=. python3 -B -m unittest discover -s experiments/frontier_short_clock
python3 -B experiments/frontier_short_clock/replay.py
python3 -B experiments/frontier_short_clock/replay.py --registered-files /path/to/registered-files --payload /path/to/short.tar.gz
```
