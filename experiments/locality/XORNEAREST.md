# Minimum XOR distance to a dictionary

## Fixed before measurement

This problem was written after the [signed-link client](https://github.com/seo-rii/durante/commit/634fbb7a2f923044dd4bbf1835f2a34d3e96132f)
and the [local command](https://github.com/seo-rii/durante/commit/ca46c1276bb4f8fbba4568bedd817aca35ef6929)
were fixed. Keep the same runtime, prices, clock and limits for both
methods and both languages. Count every registered input, including
ones where the newer estimate is further from native.

Draw a dictionary of 2^(b−1) keys with replacement from b-bit
integers. For each of 65,536 queries, find the smallest XOR distance
to a dictionary key. The output is the sum of the distances weighted
by one-based query index and the number of exact matches. A binary
trie chooses the highest matching bit first. The other solver starts
with zero at the keys and propagates distances across pairs of array
entries that differ by one bit, from low bits to high bits.

The [C++](xornearest.cpp) and [Rust](xornearest.rs) implementations
both use xorshift32 with seed 608135816 and shifts 13, 17 and 5.
Use the low b bits for keys. Continue the same stream for queries,
taking either six low bits or all b. Use widths 9, 15 and 19.
The [input registration](xornearest-inputs.json.gz) covers all
six inputs and four builds. The [request registration](xornearest-requests.json.gz)
pins all 24 worker packets and the eight limits per packet.

| Object | SHA-256 |
| --- | --- |
| Original bare client | `6539d71f957f70c923c213dda7d0c1fcbb6750ae28373ae4686f84a764dfd2a2` |
| Signed-link bare client | `28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a` |
| Installed v15r1 client | `8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf` |
| Frozen model | `a30d8beb9a8f1341ca3ba2a0b3a1e78fe8206c399dad13b79e717fdb246206bd` |
| Input plan | `5c1b7d9b7862984cdf2a98f62f43b988fd9edec2d55e8b083c1661adcdeb97c6` |
| Worker requests | `7515e1b23b4f78e8ec5d6fab04e2c27bf16ea7190b1d339f07c0209a043d57e7` |
| Bare input order | `9bd850eea43eebbd363e590055df4992f5b440f2814b69c2c9bf3dfdf6823878` |

Use the two installed CPU orders (0 and 2) and the same eight
powers of two from 2 to 256 ms as the prior transfer experiments.
The first native vote on each CPU is a baseline. Require the other
four votes to agree at that limit. Report both individual inputs
and the result of running all inputs of an executable. Use the mean
of the four later native times at 256 ms as the common time target.
Take the first estimate per CPU and keep the larger error factor.
Check all four predictions separately for stable changes.

On CPUs 1 and 2 compare the two bare clients in alternating order
with four native executions on either side. For that comparison use
the native median on the same CPU. Keep all raw measurements separate
from earlier results. No result from this problem selects a client,
price, clock or deadline. All predictions are diagnostic only.

## Results on the registered problem

The [registration](https://github.com/seo-rii/durante/commit/fe4e4643e12da667b2207a298273058dc0defe36)
preceded the first capture. The [Python oracle](xornearest.py)
checks increasing distances against a set of keys. On smaller
dictionaries the [test](test_xornearest.py) also enumerates all
candidate keys separately for each query. Each of the four binaries
and six inputs is new relative to the earlier 2,170 cases.

The [comparison](trial_xornearest.py) uses 1,152 native launches and
96 installed measurements. Eight of 192 input decisions split, as
did two of 32 executable decisions. The two orders gave the same
first-pass decision counts. A deadline is inclusive.

| First reading on either CPU | Input decisions correct | Missed timeouts | False timeouts | Executable decisions correct |
| --- | ---: | ---: | ---: | ---: |
| Native | 184/184 | 0 | 0 | 30/30 |
| Installed v15r1 | 180/184 | 4 | 0 | 29/30 |
| Original direct | 179/184 | 5 | 0 | 29/30 |
| Signed links | 179/184 | 5 | 0 | 29/30 |

All five misses were on the Rust trie. The installed client got
the 4 ms limit on the local 9-bit input right on all four runs.
The signed-link client missed all four times, estimating 3.973–3.996 ms.
The original direct readings straddled 4 ms. Changing only the bare
client produced no unanimous improvement or regression.

| Estimate against the common worker mean | Median factor | 95th percentile | Largest factor | Within 1.30× |
| --- | ---: | ---: | ---: | ---: |
| Installed v15r1 | 1.103 | 2.053 | 2.630 | 19/24 |
| Original direct | 1.105 | 2.080 | 2.597 | 19/24 |
| Signed links | 1.105 | 2.080 | 2.595 | 19/24 |

The broadest Rust trie queries took 71.670 ms on the pooled worker
reference. The signed-link estimates ranged from 27.586 to 27.635 ms.
Both the installed and direct clients missed the 32 ms limit on both
19-bit query distributions. Metering on the installed worker cost
8.949 CPU seconds against 1.348 seconds for the same number of later
native executions, or 6.64×.

On the separate 576-launch comparison against each direct CPU's own
eight-run median, both clients placed 11 of 24 cases within 1.30×.
For the ratios between broad and local query times, both placed 21
of 24 CPU-specific ratios within 1.30×. Shared-host variation can
affect the native reference. These denominators stay separate from
the worker result.

## Follow-up with one query

After seeing the misses, we [changed only the query count](trial_xor_count.py)
for global queries. The binary, seed and initial dictionary are the
same on each pair. A separate capture repeated the full query stream
alongside the single query. These 576 launches do not enter the
registered result. Each cell gives CPU 1 and CPU 2 in milliseconds.

| 19-bit build | Native, one | Signed links, one | Native, 65,536 | Signed links, 65,536 |
| --- | ---: | ---: | ---: | ---: |
| GCC trie | 42.25 / 43.28 | 30.66 / 30.66 | 52.05 / 72.19 | 35.91 / 35.91 |
| Rust trie | 50.688 / 51.815 | 22.498 / 22.455 | 76.90 / 59.17 | 27.61 / 27.62 |
| GCC array | 11.94 / 12.52 | 13.82 / 13.82 | 12.77 / 12.62 | 14.07 / 14.07 |
| Rust array | 8.62 / 8.11 | 9.71 / 9.72 | 9.07 / 8.57 | 10.02 / 10.03 |

The Rust trie already costs more than twice its estimate with one
query. That run includes startup, dictionary construction, the first
lookup and shutdown. It does not isolate insertion cost. Estimating
only the remaining queries more accurately would leave a large gap.
Keep native decisions for grading.

## Replay

Run from the Durante root with the repository and tests on the Python path.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_xornearest
python3 -B -m experiments.locality.trial_xor_count
python3 -B -m experiments.locality.trial_counters row-holdout > holdout.jsonl
python3 -B -m experiments.locality.trial_counters row-xor-count > query-count.jsonl
python3 -B -m unittest experiments.locality.test_xornearest \
  experiments.locality.test_trial_xornearest experiments.locality.test_trial_xor_count \
  experiments.locality.test_trial_client_comparison
```

Each file contains both predictions for 192 direct measurements.
Keep the registered inputs in `holdout.jsonl` separate from the later
query-count comparison. The two [worker capture](capture_long.sh)
groups are `--v15r1-xornearest-native` and `--v15r1-xornearest`.
The direct comparisons take `--capture`, `--cpu`, `--drrun`, `--base`
and `--plus` with the same [runtime](PR_RUNTIME.md) and bare clients
listed above. The old direct archive used by the worker replay is
only for pairing the registered methods. None of its times supplies a
worker vote or prediction.
