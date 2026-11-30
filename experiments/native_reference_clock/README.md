# Native CPU, reference normalization and per-executable timing

For a judge targeting a Milan CPU, the second Milan guest reproduced the reference across all 20 solver/input pairs. A fixed reference program modestly improved the median time error on that boot. On Intel Cascade Lake, the same correction increased both time error and incorrect deadline classifications. Neither normalization met the prespecified selection rule. [Frozen protocol](protocol.md) · [Registration commit](https://github.com/seo-rii/durante/commit/a2d03821214755cd08ae720c5c3d91f7af5861a9)

Each number below is the median across cells of the absolute difference between the test and reference cell medians, expressed as a percentage of the primary Milan median. Each cell median uses seven launches. There were 12 coin cells and eight range-minimum or shortest-path cells. All timings here concern completed executions. The deadline column compares single runs with limits set at 95% and 105% of the primary medians, restricted to limits where all seven primary samples agreed. These are simulated time-limit decisions.

| Method | Priced cells | Milan error | Milan incorrect decisions | Intel error | Intel incorrect decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native CPU | 20/20 | 1.63% | 7/245 | 20.45% | 92/245 |
| Native × boot reference ratio | 20/20 | 0.87% | 4/245 | 27.24% | 98/245 |
| Native × adjacent reference ratio | 20/20 | 0.98% | 3/245 | 27.50% | 98/245 |
| Frozen per-executable model | 12/20 | 6.99% | 49/154 | 6.99% | 49/154 |

The frozen forecasts estimate the same primary Milan time on both hosts, so their scores are identical by construction. On the same 12 priced cells, raw native CPU's median error was 1.63% on Milan and 21.01% on Intel. The existing model thus retained value as a diagnostic for known programs when the physical host differed, while leaving all eight previously unregistered solver/input pairs unpriced.

## Why one host multiplier fails on these observations

The fixed integer reference ran faster on Intel (20.190 ms) than on primary Milan (21.328 ms). Yet binary-bundle knapsack on the mixed inventory took 96.505 ms on Intel against 53.129 ms on Milan, while the dense residue case took 1.127 ms against 1.371 ms. The sign of the machine difference depends on which program executes.

A post hoc check gives the best possible common multiplier for the 20 observed cell medians, even granting access to their target values. The smallest and largest Intel/Milan ratios were 0.8220 and 1.8164. For those extremes the optimal scale is 2/(low+high), leaving a worst relative error of (high−low)/(high+low), or **37.69%**. Choosing favorable individual measurements anywhere inside each observed seven-sample range still forces at least **31.52%** error on one case. The calculation concerns one constant across this panel. [Bound calculation](scalar_bound.py) · [Raw evidence and per-cell results](results.json)

The two extra reference processes per solution raised total measured CPU to 4.39× solution CPU on the repeat Milan boot and 3.30× on Intel, excluding nine fixed startup anchors per host. Boot-only scaling needs just the nine anchors. In the separate near-limit simulation, rerunning cases whose first time was within 5% of a deadline used 32 extra native executions on Milan and left the first-run error count at 2/35. On Intel it used six extra runs and moved from 13/35 to 12/35. Repeating a measurement can reduce noise, but these results give little leverage against a systematic architecture difference. [Full stable and mixed comparisons](results.json)

## Implications for the judge

Use homogeneous, CPU-pinned workers for official time decisions when that infrastructure is available. If submissions normally run on heterogeneous workers, dispatch the deciding run to the reference pool. A stable but substantially faster or slower CPU can put an incorrect estimate well outside a narrow retry band. Keep per-program estimates for investigation of known workloads, and compare any proposed deciding clock on previously unseen binaries. A virtual-work budget would define a separate contest metric and would need published semantics and independently validated problem limits.

This was a three-VM experiment with static single-process C++ executables, short runs, a single compute-bound reference kernel and one Intel host. It evaluated neither shared Cloud Run workers nor managed runtimes or sustained contention. Actual HTTP verdict and caller-cost evidence from a separate 180-trial audit is available in [aonohako #241](https://github.com/seo-rii/aonohako/pull/241).

```sh
python3 -B experiments/native_reference_clock/replay.py
python3 -B -m unittest experiments.native_reference_clock.test_score experiments.native_reference_clock.test_corpus
```

To rebuild the overlay, use Debian g++ 12.2 and the prior registered runtime and three coin binaries from the [coin study](../coin_solver_clock/operator.md). The source repository passed to the build command must contain the pinned aonohako commit. The optional replay argument verifies the rebuilt overlay against the enrolled digest.

```sh
python3 -B experiments/native_reference_clock/build.py --registered-files /path/to/registered --judge-sources /path/to/aonohako --output /tmp/native-reference-bin
python3 -B experiments/native_reference_clock/prepare.py /tmp/native-reference-bin /path/to/registered /tmp/native-reference.tar.gz /tmp/native-registration.json
cmp /tmp/native-registration.json experiments/native_reference_clock/registration.json
python3 -B experiments/native_reference_clock/replay.py --payload /tmp/native-reference.tar.gz
```
