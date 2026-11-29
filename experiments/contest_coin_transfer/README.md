# Predicting minimum-coin CPU time for an unseen executable

A shared model trained on 34 older measurements predicted the native CPU time of the held-out breadth-first solver within 20% on all four new inputs on each of two separately booted Milan guests. Across all three solvers it reached **9/12 on each boot**. The registered public judge's instruction/REP pricing rule reached **0/12** when applied to the same complete standalone observations. The largest remaining error for the shared model came from binary-bundle knapsack. [Frozen scoring design](protocol.md) · [Per-cell predictions and raw samples](results.json)

| Model | Within ±20%, first / second | Median absolute relative error | Largest absolute relative error |
|---|---:|---:|---:|
| Public instruction/REP prices | 0/12 · 0/12 | 182.2% · 178.6% | 521.4% · 521.2% |
| Shared cycles and operand bytes, 34 older cells | 9/12 · 9/12 | 6.3% · 9.7% | 35.7% · 36.1% |
| Cycles and operand bytes fitted per known executable | 6/8 · 6/8 | 3.2% · 2.1% | 32.9% · 33.3% |
| Two native endpoints per known executable | 6/8 · 6/8 | 3.5% · 5.2% | 48.2% · 48.5% |
| Exact descending-loop iterations, bundle solver only | 4/4 · 4/4 | 3.4% · 4.0% | 14.7% · 15.7% |

The shared fit predicts `1,312,572.970 ns + 0.114208015 ns × cycles + 0.058124731 ns × nominal operand bytes`. The training set contained neither the frontier executable nor any of these four inputs. The residue and bundles executables each contributed seven older cells. All twelve median counter vectors matched across the two new boots. Each native time is the median of five launches. Second/first native CPU medians ranged from 1.000 to 1.053. The median across cells of combined-meter CPU divided by native CPU was **53.0× and 52.2×**. This overhead includes the standalone instrumented launch. [Training measurements and fits](score.py) · [Registration commit](https://github.com/seo-rii/durante/commit/be413393052d9f3f3210ce106e7647c68789ce01)

## One unseen solver, four inventories

| Frontier input | Target | Native CPU, first / second | Public-price estimate | Shared estimate |
|---|---:|---:|---:|---:|
| stepped | 350,513 | 5.42 · 5.47 ms | 15.36 ms | 5.39 ms |
| upper-band | 350,513 | 5.08 · 5.17 ms | 14.28 ms | 5.12 ms |
| mixed | 1,150,789 | 12.89 · 13.48 ms | 52.13 ms | 15.24 ms |
| modular | 1,150,789 | 5.28 · 5.56 ms | 13.27 ms | 4.90 ms |

For the larger target, the mixed and modular inputs have the same target amount, denomination count and largest coin. Five of the six modular denominations are multiples of 512. The breadth-first search enqueues newly reachable amounts and stops when it dequeues the target. Changing denominations can therefore change the number of amounts it visits, even for similar solution depths. The shared model tracks the timing difference on both guests. [Held-out inputs and independent oracle](corpus.py) · [Original frontier implementation](https://github.com/seo-rii/aonohako/blob/3d9c9a4d41841df58b2557fc902bc61f79480817/docs/durante/gce-v13-coin-live/frontier.cpp)

## Where accuracy still falls short

For the modular input the shared forecast for **bundles** was **25.24 ms**, compared with native medians of **39.27 and 39.48 ms**. The separate seven-cell fit for this binary predicted **26.34 ms**. The previously frozen source-specific loop count predicted **38.04 ms** and stayed within 20% on all four bundle inputs on both guests. This count requires the registered implementation. Across the four residue inputs, the shared model stayed within 20% on both guests. The per-binary and source-specific methods apply to fewer cases; none was used to choose or modify the shared model after seeing the new results. [Signed errors and fitted coefficients](results.json)

The public-price comparison uses complete counts from the standalone runtime. A real public verdict depends on which counters the worker enables, the policy binding, the cutoff and any native confirmation. For an observed budget crossing without a complete report, the public study retained a censored observation. [Public HTTP and native measurements](https://github.com/seo-rii/aonohako/pull/231)

## Replay

The two private CPU-1 guests ran 120 native and 72 combined trials in total. Replay checks the original ELF hashes, schedule, answers, terminal records and live pages, counter agreement and the deletion of both instances, boot disks and temporary keys. Run the checks from the repository root.

```sh
PYTHONPATH=. python3 -B -m unittest discover -s experiments/contest_coin_transfer
python3 -B experiments/contest_coin_transfer/replay.py
```

Set `DURANTE_COIN_TRANSFER_OVERLAY` to the #230 archive to run the optional ELF test on all twelve solver/input pairs. The full byte-for-byte payload check also takes its two parent archives.

```sh
python3 -B experiments/contest_coin_transfer/replay.py --payload /path/to/coins.tar.gz \
  --previous-payload /path/to/shape.tar.gz --aonohako-payload /path/to/paths39.tar.gz
```
