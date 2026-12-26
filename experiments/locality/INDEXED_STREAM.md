# Can the same lookup rule handle a fixed base and a moving index?

## Before timing the two new problems

The [lookup client](GATHER_STORE.md) samples a sequential stream
of keys followed by a table read. GCC also generated loops using a
fixed base plus a changing index scaled by four for the stream. The
[indexed client](https://github.com/seo-rii/durante/commit/2506e48b241f9145f9f002196f33b486cebfdd3c)
recognizes this form. Require distinct registers for the base and
index, the same address as the recorded stream, a stable base and
an observed four-byte step in either direction. Keep the other
checks, sampling, prices, deadlines and worker conversion unchanged.
No problem, compiler, size or input selects a clock.

The [two earlier pairs](READY_WINDOWS.md) are development data.
On permutation placement the extra address form corrected one
pooled submission at 24 ms. No other settled submission changed
on either grid for those four problems. This observation motivated
the following independent comparison.

* [Last events](lastowner.py) gives several keys the same owner.
  Compare tracking positions directly and reducing by key first.
  Draw events uniformly or concentrate most events on a small subset.
* [Shortest spans](shortspan.py) uses positive values. Compare a
  moving window with binary searches on prefix sums, on independent
  values and regularly spaced bursts.

Use GCC and Rust for each implementation. Each of the eight programs
gets four sizes and both input orders, for 64 cases disjoint from
the earlier 2,690. Freeze the [regular requests](trial_owner_span.py)
at 2, 4, 8, 16, 32, 64, 128 and 256 ms, and [additional requests](trial_owner_windows.py)
at 12, 20, 24 and 28 ms for every case. On this second grid repeat
the 256 ms requests solely to measure drift. Keep the grids separate.

Use the [target-ready server](TARGET_READY.md) on CPUs 0 and 2.
Each native recording runs three votes per CPU per request, twice
in separate rounds. This gives 6,144 regular launches and 3,840
additional launches including 768 controls. Each round leaves the
first vote on each CPU for the native baseline and uses the other
votes as the reference. Also check 256 installed measurements.

Compare [both direct clients](trial_indexed_pairs.py) in opposite
orders on CPUs 0 and 2. Each case gets four native runs, ABBA or
BAAB, then four native runs per CPU. Check answers, identities and
order on all 1,536 launches. Report the ratio of total metered CPU
time and reuse the same four readings per client on both grids.

Report the first, second and pooled references. A submission passes
if every reference vote passes on all eight inputs. It times out
if at least one input has unanimous timeouts. Report mixed outcomes
separately. For each grid count false and missed timeouts at both
input and submission level. Check which input caused each predicted
timeout. For evidence of transfer require a corrected settled input
in both rounds with no new consistent errors on either grid. A
submission correction also needs a correct timeout on the same
input for a newly predicted timeout. Keep development results out
of these counts. This experiment cannot enable a judging mode.
