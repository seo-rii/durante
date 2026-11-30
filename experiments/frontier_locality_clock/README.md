# Visited-array locality and breadth-first search CPU time

A counter at one visited-byte load brought **18/18 held-out inputs within ±20% of native CPU on each of two AMD Milan boots**. Refitting the queue price on the same historical data reached 15/18 and 14/18. The cheaper control using the existing histogram's count of failed bounds checks reached 17/18 on each boot. All 72 forecasts were published before the first native holdout run. These prices apply to the registered minimum-coin BFS executable. [Frozen protocol and predictions](https://github.com/seo-rii/durante/tree/c0db21b178829e7a5a81f4a9b706555b37117718/experiments/frontier_locality_clock) · [All native times and errors](results.json)

| Frozen forecast | Within ±20% on the two boots | Median absolute error | Worst absolute error |
|---|---:|---:|---:|
| Original queue and fill model | 13/18 · 12/18 | 15.38% · 16.73% | 27.95% · 26.37% |
| Queue price refitted on 28 inputs | 15/18 · 14/18 | 11.63% · 13.22% | 25.27% · 23.64% |
| Queue and failed bounds checks | 17/18 · 17/18 | 5.48% · 4.60% | 20.87% · 23.22% |
| Queue and simulated visited-load misses | 18/18 · 18/18 | 5.11% · 5.09% | 13.31% · 17.02% |

Across two independent Aonohako workers, the same locality forecasts covered 17/18 on each boot. Failed bounds checks covered 18/18 on both. Operators can derive that feature from two already recorded branch counts. Neither comparison grants a new deciding clock. [Public worker experiment](https://github.com/seo-rii/aonohako/pull/239)

## What the probe distinguishes

The profiler observes the actual visited-byte address, subtracts the start of the array, and looks up its 64-byte line in a 512-slot direct-mapped table. It counts eligible reads and misses from a cold table. The source of the frozen historical discrepancy becomes observable. At scale 3 the scattered search made 1,104,183 eligible reads and 449,612 simulated misses. Compact made 1,177,185 reads and 9,216 misses. The counts matched an independent BFS and matched across boots. Other memory references, real cache replacement and measured CPU stall cycles are outside the model. [Historical counts](historical.json) · [Measured instruction and inline counter](client.c)

For the prospective control we reversed each of two denomination lists at three array sizes. At a given width and scale, reversal preserves the answer, the array size, queue count and eligible reads. On the five pairs with a nonzero predicted difference, the miss model picked the faster order **4/5** times on the first boot and **3/5** on the second. The two nine-sample native ranges overlapped for **every pair on both boots**. For example, at the largest narrow input, reversal eliminated 39,228 simulated misses and predicted a saving of 0.090 ms. Reversal took longer on both boots. The overall accuracy gain is reproducible on this panel, while ordering two close solutions remains uncertain. [Per-pair predictions and native ranges](results.json)

## Collection and reproduction

Each independent guest used CPU 1 with SMT disabled, running 162 native processes, 36 full histograms, and 36 locality probes. The per-input median ratio of profile CPU to native CPU was 7.82× / 7.93× for the full histogram and 7.47× / 7.48× for the locality-only probe. These are the costs of two different instrumentation runs. The current experiment uses both to validate feature counts independently. [Guest package and schedule](registration.json) · [First boot](evidence/primary/cloud.json) · [Second boot](evidence/repeat/cloud.json)

The Python replay uses the checked-in captures. To run the CTest on the original executable, use the operator's six registered files and the public DynamoRIO 11.3 SDK. Build on Linux x86-64 using release mode and GCC 12. [Registered file recovery and SDK instructions](../frontier_fill_clock/README.md#recover-the-six-registered-binaries)

```sh
python3 -B experiments/frontier_locality_clock/replay.py
cmake -S experiments/frontier_locality_clock -B /tmp/frontier-locality-build \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=gcc-12 \
  -DDynamoRIO_DIR="$PWD/toolkit/sdk/DynamoRIO-Linux-11.3.0-1/cmake" \
  -DDURANTE_FRONTIER_REGISTERED=/path/to/registered
cmake --build /tmp/frontier-locality-build --target frontier_locality
ctest --test-dir /tmp/frontier-locality-build --output-on-failure
python3 -B experiments/frontier_locality_clock/collect_historical.py \
  --registered-files /path/to/registered --client /tmp/frontier-locality-build/libfrontier_locality.so
```

For a new input, the targeted operator measures queue, fill and locality counters in one run. The original histogram operator can also price bounds rejections. [Build instructions and usage](single_pass/README.md)
