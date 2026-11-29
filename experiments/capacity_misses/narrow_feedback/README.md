# Narrow store-to-load feedback in edit distance

On two CPU-pinned Milan guests, recognizing a narrow DP value reloaded in the next loop iteration raised the share of held-out time ratios within ±20% from **12 to 17 of 20**. It corrected 15 incorrect relative deadline decisions per guest and introduced zero errors against the instruction-based control. Median joint collector CPU was **1.151× and 1.148×** the ordinary meter. The three remaining time misses on each guest were the rolling two-row solver. [Frozen protocol](https://github.com/seo-rii/durante/commit/1cb80a58f90f6a80062361dfddb983882019b4d1) · [Results and individual cells](results.json)

| Clock | Median absolute relative time error, primary / repeat | Within ±20%, per guest | False accepts, primary / repeat | False timeouts, primary / repeat |
| --- | ---: | ---: | ---: | ---: |
| Instructions + REP bytes (W) | 15.92% / 15.95% | 12/20 | 15 / 20 | 3 / 3 |
| W + word feedback visits (H) | 8.86% / 9.17% | 17/20 | 0 / 5 | 3 / 3 |
| W + candidate word-loop visits (U) | 8.86% / 9.17% | 14/20 | 0 / 4 | 9 / 9 |

The original 32-bit full table was the reference on each input. A price of 111848771233/4471864320 work units per visit (about 25.012) matches the primary small-input median ratio of the original 16-bit and 32-bit tables. H and U contribute the same training count. Other implementations, including the narrow solver using 32-bit intermediates and the explicit register-carry solver, were withheld from the fit. The latter has H = 0 and U = 6,420,480 on the small input. Counting every candidate word loop overestimated this solver by 88–95% across the six input/boot observations and introduced six false timeouts on each guest. [Original public edit-distance study](https://github.com/seo-rii/aonohako/pull/195) · [Registered matched compiler controls](https://github.com/seo-rii/durante/commit/7ac5f13625c2fd5cdaefcf2d0790cf61cc288387)

Each guest ran 24 unique ELF/input pairs across three inputs. On each pair, five native, two ordinary Durante and two joint runs checked the expected answer. Both observed the same H, U and W per pair, and within each boot all ordinary instruction and REP counters agreed with joint collection. CPU 1 recorded zero steal ticks on both guests. Individual joint/ordinary median CPU ratios ranged from 1.060× to 1.274×. The median collection cost passed the registered 1.25× gate. The accuracy gate required all 20 held-out ratios on each boot. The two-row solver was overestimated by 35–43%, and five false accepts remained on the repeat boot. Seven primary and two repeat native deadline cells straddled the boundary. The 200 deadline comparisons use all pairings of completed native CPU measurements. [Primary measurements](evidence/primary.tar.gz) · [Repeat measurements](evidence/repeat.tar.gz) · [Resource cleanup](evidence/cloud.json)

## What the diagnostic counts

The v1 latency calculation tracks register and flag dependencies in a self-loop. Its load readiness depends on address-register readiness. This experimental x86-64 client examines an additional memory dependency during translation. A candidate loop ends in a direct conditional branch to its own block start, has exactly one memory-writing instruction (a register MOV to a 16-bit ordinary base/displacement address, optionally indexed), and has an earlier zero-extending word load. U counts candidate block visits. H additionally requires that the load on the next iteration address exactly the preceding store destination. It checks the base and index from the store through the back edge to the load and accepts preserved registers or recognized 64-bit constant increments. The loaded register must also have a syntactic register or condition-code path to the value stored in its own iteration. This includes possible paths through conditional moves and partial-register updates. [Client](client.c) · [v1 latency model](../../../client/latency_bound.h)

Each matched block gets one inline increment in one of two disjoint counters. U is their sum. Entry is charged even when the final conditional branch falls through. A first loop iteration in a larger entry block can be absent from the reported visits. This metric covers recognized scalar 16-bit loops and counts opportunities; it measures neither actual store-forward stalls nor a universal cost of narrow arithmetic. It runs only on complete single-threaded workloads with traces disabled. Production timing and admission use their existing clocks.

## Reproduce

Run the Python checks from this directory with the repository's Python 3.11 and NumPy study environment.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

With the patched launcher and the DynamoRIO 11.3 SDK, make libdrx.so and libdrreg.so available in the launcher's ext/lib64/release alongside libdrmgr.so. The assembly fixture checks exact counts for a value path, a condition-code path, mismatched address or stride, overwritten data, two stores and a 32-bit loop.

```sh
cmake -S . -B /tmp/feedback-build -DCMAKE_BUILD_TYPE=Release \
  -DDynamoRIO_DIR="$SDK/cmake" -DDURANTE_TEST_DRRUN="$DRRUN"
cmake --build /tmp/feedback-build
ctest --test-dir /tmp/feedback-build --output-on-failure
python3 -B prepare.py /path/to/edit-width.tar.gz /tmp/feedback-build/libnarrow_feedback.so \
  "$SDK/ext/lib64/release" /tmp/new-feedback.tar.gz
python3 -B replay.py --verify --payload /tmp/new-feedback.tar.gz
```
