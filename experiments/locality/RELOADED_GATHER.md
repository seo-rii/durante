# When the compiler reloads the array base

The [guarded lookup experiment](CHECKED_GATHER.md) missed the
most expensive random reads in `recentids`. In its Rust loop,
each bounds check starts with a pointer load from a stack slot.
The first indexed read overwrites that pointer.

The new client uses the index at block entry and the base after the
program loads it. If the indexed read would overwrite the base, save
the register in a spare thread-local slot just before that read.
Require both guards to reload their bases, the same dependent store
and an observed one-element step. A change to either observed base
breaks the comparison. Changes between samples may be invisible.
Keep the original indirect read and index pressure counts. Only the
second indexed read can add a wait, under the existing distance,
line and page checks.

The client uses no problem, input or compiler identifiers. This study
keeps the sampling frequency, delay constants, model and worker fixed.

## Development data

The previous independent study now serves as development data.
Keep both rounds of its native votes and its installed v15r1
recordings. Compare the guarded client with the new client in
[two direct runs](trial_reload_pairs.py). Each row counts decisions
with unanimous native votes across both rounds. An error means all
four estimates disagreed. There were no splits on these decisions.

| Decision | Settled | Installed errors | Guarded errors | With reloads |
| --- | ---: | ---: | ---: | ---: |
| Original input and limit | 456 | 29 | 26 | 23 |
| Original submission and limit | 55 | 10 | 9 | 7 |
| Intermediate input and limit | 239 | 42 | 38 | 34 |
| Intermediate submission and limit | 32 | 22 | 19 | 16 |

All five corrected submission decisions (16, 20, 24, 28 and 32 ms)
come from **one** confirmed late input,
`recentids/rust-direct/2097152/uniform`. Its mean estimate rose from
13.317 to 43.039 ms. The native means were 155.497 and 113.293 ms.
Both rounds support all five changes. Neither grid had a unanimous
regression. The median multiplicative error against the original
native round went from 1.55× to 1.54×. The largest error fell from
11.68× to 5.41×, now on `twostep/rust-direct/2097152/global`.

Measured CPU time totaled 26.621 and 26.357 seconds. The change
was +0.13% on CPU 4 and −2.09% on CPU 6, with 34 of 64 cases faster
in the combined run. This does not establish a speedup.

## Independent comparison planned before collection

Keep all 64 [registered cases](trial_join_pairs.py). Their eight
binaries and sixteen inputs are disjoint from the previous 2,818
cases. Include both methods regardless of the generated instructions.

* [Batch joins](batchjoin.py) ask which categories occur within each
  batch of events. Compare direct lookups with mapping all event
  keys to categories up front. Use uniform and block-local orders.
* [Request pairs](bucketpairs.py) count unordered pairs that map
  to the same bucket. Compare direct counting with first aggregating
  by key. Use global and local requests.

Use GCC and Rust at 16,384, 131,072, 524,288 and 2,097,152 elements.
Keep the exact development libraries and the reversed case orders
on CPUs 4 and 6. Bracket each ABBA or BAAB sequence with four native
controls per side for cost comparisons. Obtain the reference votes
from two native rounds on CPUs 0 and 2 through the target-ready
server. Use the installed worker on the same two CPUs.

Record the original 2, 4, 8, 16, 32, 64, 128 and 256 ms grid and
the [12, 20, 24 and 28 ms grid](trial_join_windows.py) with its own
256 ms control. Keep censored results as timeout votes. Separate
mixed references, split estimates, missed timeouts and false
timeouts. A submission times out when any input exceeds its limit.

Look for a submission correction explained by the same confirmed
late input on both rounds, with no new stable errors on either grid.
Report timing error and CPU cost separately. Retain null results
and regressions. A correction at several limits for one input counts
as evidence from one input. Keep the default judge unchanged.

## Independent results

**The reload change did not alter any deadline decision.** Both
direct clients placed each of the four estimates on the same side
of every limit for every input, including those with mixed native
votes. Every unanimous error missed a timeout.

| Decision | Settled | Mixed | Installed errors | Guarded errors | With reloads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original input and limit | 483 | 29 | 18 | 16 | 16 |
| Original submission and limit | 60 | 4 | 6 | 5 | 5 |
| Intermediate input and limit | 239 | 17 | 28 | 24 | 24 |
| Intermediate submission and limit | 32 | 0 | 22 | 19 | 19 |

Both direct clients corrected the installed worker at 20, 24, 28
and 32 ms on `batchjoin/gcc-direct`. Its largest uniform input
was a confirmed timeout at all four limits. Across the original
and repeated recordings its mean native times were 50.063 and
52.681 ms. The installed estimate averaged 16.207 ms. The guarded
and reload estimates averaged 54.371 and 54.450 ms. These gains
were already present before the reload change.

The direct clients had median errors of 1.24× and worst errors of
3.06× against the original native round. Both underestimated the
largest global input to `bucketpairs/rust-direct` at about 16.58 ms,
compared with native means of 50.758 and 47.729 ms.

A linear scan of the eight registered binaries decoded 1,588,220
instructions in their text sections. Checking short conditional
back edges found no three-block match. A linear scan can miss
other block boundaries. These programs provide no independent
evidence for the new path.

Measured CPU time rose from 23.800 to 23.942 seconds, +0.65% on
CPU 4 and +0.54% on CPU 6. Only 16 of 64 cases were faster with
reload tracking. Neither the accuracy nor the cost result warrants
changing the default judge.

## Replay

The [guarded](https://github.com/seo-rii/durante/commit/1081e0d7bd7aaef159a5e69883b55428264afad3)
and [reload](https://github.com/seo-rii/durante/commit/5f3992c24b0a7f6edaeb78e6b306d46de846f648)
libraries have fixed identities in the direct schedule. Run these
commands from the repository root with NumPy installed.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_links_worker --join-pairs
python3 -B -m experiments.locality.trial_reload_results ids-steps
python3 -B -m experiments.locality.trial_reload_results join-pairs
python3 -B -m unittest experiments.locality.test_trial_checked_pairs experiments.locality.test_trial_checked_results
```

Each group verifies 10,240 distinct worker responses across the
two native grids and the installed library. Each direct comparison
includes 512 metered launches and 1,024 native cost controls.
