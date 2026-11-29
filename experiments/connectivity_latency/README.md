# How memory operand bytes change a 64 ms connectivity clock

Adding nominal memory operand bytes to Durante's latency estimate corrected a known reversed ordering and improved absolute-time forecasts on a previously untimed solver. The registered relative-accuracy test passed. For one new graph/solver pair, the forecast crossed the deadline in the wrong direction. The combined meter cost a median **82.70× native CPU** on the new solver across four graphs. This evidence supports continued diagnostics and retaining native confirmation for deadline decisions. [Raw GCE records](evidence/guest.tar.gz) · [Machine-readable per-case results](results.json.gz)

## Which feature explains the reversal?

The historical native judge accepted tree/rebuild six times and timed out braided/component_scan six times at 64 ms. Their native completion medians on the first boot were 61.23 and 92.20 ms. The repeat boot gave 61.31 and 90.38 ms. On our standalone guest the latency bound put the timeout case first too. Its 2.30× larger byte count distinguishes it. The registered fit priced a static cycle at 0.127196 ns and one nominal operand byte at 0.049118 ns. The fitted coefficients describe this training set.

| Observation | tree/rebuild, actual AC | braided/component_scan, actual TLE |
|---|---:|---:|
| Standalone instructions | 627,054,503 | 611,888,713 |
| MOVS / STOS bytes | 0 / 1,984 | 0 / 1,984 |
| Static latency cycles | 162,381,717 | 156,247,058.5 |
| Memory operand bytes | 692,601,231 | 1,595,121,645 |
| Fitted cycles + bytes | 54.67 ms | 98.22 ms |

Across 28 cells the ordinary counters matched exactly between the three direct instrumentation modes, both on the first repetition and on the medians. All five counter values in the combined mode were constant across its three repetitions in every cell. Compared to the actual original HTTP full-clock records, the standalone first and median instruction counts differed for **all 24 original cells** on both boots. Direct runs counted 30,520–30,663 fewer instructions (largest relative difference 0.156%). MOVS and STOS values matched. The table uses the direct counters used in training and forecasting.

An exploratory bound additionally compares every native-unanimous AC/TLE pairing among the 24 original cells. It allows any nonnegative coefficient for every listed counter, a nonnegative intercept and the most favorable raw-run feature ranges. Instructions plus MOVS/STOS leave one dominated pair that cannot be separated at 64 ms. The strongest relative-error witness for those counters requires at least 36.30% error on one of ordered/rebuild or tree/component_scan even using conservative native extremes. With latency plus bytes, no pair remains dominated and the strongest pairwise lower bound drops to 9.25%. This bound uses both observed boots and does not measure out-of-sample fit quality. [Bound calculation](ordering.py)

## Transfer to separate cells

Cells within ±20% of median native CPU and median absolute relative error are shown together. The native labels and counterexample for the original 12-cell holdout were public before registration. The new ELF was untimed when the protocol was published. The guest wrote its prices and bound their hash to later trial rows after 216 legacy measurements. All seven sets of four forecasts were written and hashed after the next 36 instrumented runs, before the first fresh native execution.

| Model | Original holdout, first boot | Original holdout, repeat | New ELF on four graphs |
|---|---:|---:|---:|
| Fixed 444139 / million | 0/12 · 178.0% | 0/12 · 182.9% | 0/4 · 205.5% |
| Fixed 178282 / million | 7/12 · 17.6% | 6/12 · 17.3% | 1/4 · 22.6% |
| Instructions | 3/12 · 24.8% | 4/12 · 23.4% | 3/4 · 17.3% |
| Static cycles | 3/12 · 26.9% | 4/12 · 26.8% | 1/4 · 22.5% |
| Operand bytes | 5/12 · 22.1% | 4/12 · 22.4% | 1/4 · 31.9% |
| Instructions + bytes | 8/12 · 12.6% | 8/12 · 12.1% | 1/4 · 20.6% |
| **Static cycles + bytes** | **8/12 · 13.1%** | **8/12 · 13.5%** | **3/4 · 18.8%** |

The primary fit beat the revised fixed price on both registered metrics in all three evaluation groups. Its worst relative errors were 39.1%, 42.0% and 31.0%, respectively. Four original holdout pairs missed ±20% on both boots, namely ordered/component_labels, ordered/component_scan, tree/rollback and tree/search. Holdout coverage on both boots was 2/4 for the new graph alone, 4/6 for the new solvers alone and 2/2 for their intersection. Training-set coverage was only 3/12 on the first boot and 2/12 on the repeat. Among the 24 original cells, all 20 unanimous accepts and all four unanimous timeouts were classified correctly at 64 ms.

| Fresh lazy snapshot solver | Native median | Frozen cycles + bytes | Signed error | 64 ms threshold comparison |
|---|---:|---:|---:|---|
| ordered | 31.06 ms | 40.68 ms | +31.0% | both below |
| shuffled | 34.32 ms | 40.90 ms | +19.2% | both below |
| braided | 61.36 ms | 72.61 ms | +18.3% | **false timeout** |
| tree | 54.49 ms | 56.42 ms | +3.5% | both below |

All four fresh medians were below 64 ms. Every braided native repetition was below the limit (59.895, 61.359 and 63.052 ms). That cell counted as a ±20% success while crossing the category boundary. The four fresh cells reuse known graph inputs and cover one new algorithm on one processor architecture. The original test exercised actual HTTP deadline verdicts. The fresh test leaves active deadline behavior on this ELF unverified.

## Cost

Ratios use each cell's median child CPU and then report the median across cells. The last column compares modes on the same guest for the same target. Historical native denominators come from the separate original judge boot and its different launch/accounting path. The new ELF has a matched standalone native reference on this guest.

| Cohort | Ordinary / native | Latency / native | Combined / native | Combined / ordinary |
|---|---:|---:|---:|---:|
| 24 original | 8.51× | 9.46× | 80.10× | 10.11× |
| 4 new | 5.80× | 7.40× | 82.70× | 14.56× |

The new solver's combined/native ratios range from 73.02× to 90.49×. Median combined child CPU across those four workloads was 3.42 s, with individual medians up to 5.04 s. Across all 84 executions of each instrumented mode, summed wall times were 17.71 s ordinary, 22.34 s latency and 239.63 s combined. Twelve fresh native completions took 0.55 s of summed wall time. This cost includes the ordinary live-clock writes in every instrumented mode. [Per-case CPU and elapsed data](results.json.gz)

## Corpus and measurement

All four graph streams and the six original static C++ solvers are byte-identical to the source grading study. The new static solver retains component labels until an edge changes, then rebuilds them on the next query. Its four outputs match all 17,837 expected answers. The focused tests also check repeated queries, cycles, splits, reverse deletion and edge reinsertion against an independent union-find implementation. [Original HTTP study](https://github.com/seo-rii/aonohako/tree/1e0a9cd07e8f14f3194c86c706ab6a2bb5d79b45/docs/durante/gce-v13-connectivity-64ms) · [Solver](lazy_snapshot.cpp) · [Tests](test_lazy.py)

A private GCE n2d-standard-4 Milan boot ran a serial CPU1 schedule with SMT disabled. Each standalone target inherited CPU1 affinity and disabled ASLR. Whole-launch CPU includes setarch, the launcher and instrumentation on measured runs. Wall time spans process creation through wait4. This measures direct completion overhead. HTTP transfer, controller work and active deadline polling are outside the measured interval. Each Durante mode wrote the ordinary v13 live work file, and its final words matched the complete uninterrupted terminal report. The combined mode reports the static latency bound in sixteenths of a cycle and nominal memory operand width in bytes. These count totals carry no address-locality or observed memory-miss data. [Frozen collection](guest.py) · [Binary and input identities](registration.json) · [Platform and cleanup](evidence/cloud.json)

The twelve training cells cross ordered, shuffled and braided graphs with rollback, block DSU, search and rebuild. Each cell contributes equally to the squared relative-error objective. The original 12-cell holdout covers four original solvers on the new tree graph, two added solvers on the three original graphs, and the remaining two graph/solver combinations. Historical CPU values are the medians of three completed 4,000 ms native HTTP observations per boot. The six 64 ms native verdicts per original cell are independent actual judgments. The new solver has three ample direct native completions per graph. Its AC/TLE labels below describe a 64 ms threshold comparison on whole-launch CPU. [Preregistration](https://github.com/seo-rii/durante/commit/7ce58d9e0713a6a7540efe6d43702742cd99abf4) · [Fit](model.py)

## Replay

Use Python 3.11 or newer. From this directory, supply the original aonohako evidence directory. Both HTTP archives are authenticated against the registered hashes. The replay checks the raw child journal, both on-guest hash boundaries, all 252 live and terminal reports, all output hashes, resource deletion and the complete per-case score.

```sh
git clone https://github.com/seo-rii/aonohako.git /tmp/aonohako-clock-reference
git -C /tmp/aonohako-clock-reference checkout 1e0a9cd07e8f14f3194c86c706ab6a2bb5d79b45
reference=/tmp/aonohako-clock-reference/docs/durante/gce-v13-connectivity-64ms/evidence
python3 -B -m unittest -v test_lazy test_model test_stats test_receipts
python3 -B replay.py "$reference"
```

To reconstruct the input archive, use the original 64 ms transfer payload, the sealed v13 install and a Debian g++ 12.2.0 static build of the new solver. Compare the generated registration to the committed one before running a guest.

```sh
g++ -std=c++20 -O2 -pipe -static -s -Wl,--build-id=none lazy_snapshot.cpp -o /tmp/lazy_snapshot
python3 -B prepare.py /path/to/connectivity-64ms.tar.gz "$reference" /path/to/v13-runtime /tmp/lazy_snapshot /tmp/clock.tar.gz /tmp/clock-registration.json
cmp registration.json /tmp/clock-registration.json
```
