# Can a single saved address component recover scalar updates?

## Plan before timing the return interval and subset sum problems

The [compute experiment](COMPUTE_PAIRS.md) missed six timeouts in
both native recordings. On ballots the GCC and Rust builds compute
an address within the loop. GCC writes some fields in reverse order.
Other builds overwrite the pointer or index after their last store.
The next branch callback can no longer recover that address from
live registers alone.

The [candidate](https://github.com/seo-rii/durante/commit/95bb0dbffe78e366a10aced8a8d8793ee8d9a0cf)
accepts a reversed pair of adjacent fields and can save a single
address register before a store. It uses the existing branch
callback, distance bands, worker clock and prices. Keep both
clients fixed for the entire comparison. Neither is an installed
worker.

| Client | SHA-256 |
| --- | --- |
| With compute metadata | `4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3` |
| With a saved register | `8b9f175d19bfcdee58f01142322e019583ce80ba358c7208483353fb9d829646` |

### Earlier inputs

All 73 earlier problems are development data. A pilot on ballots
and rectangle sums informed this experiment. Exclude its direct
runs. Repeat all 2,316 direct cases in both orders on CPUs 1 and 3
and compare 2,156 with their original worker votes. Separate the
first 71 problems and the two most recent ones. Reuse the original
[limits](JUDGE_GRID.md), [selected limits](WINDOWS.md) and the two
recordings on ballots and rectangle sums. Keep all regressions,
including those affecting a single input.

### Independent check

* [Return intervals](recency.py) totals the absolute changes in visit
  intervals for each object. Store the two latest visit times in
  records or in two arrays. Compare uniform visits with visits
  concentrated on a small subset of objects.
* [Subset sums](subsetweights.py) counts distinct reachable weights.
  Update single bytes or packed words in descending order. Use
  dense weights and multiples of 64. This tests sequential writes
  with and without word shifts.

Keep all 64 inputs, even for executables with no qualifying loop.
Check that all eight executables and sixteen input streams differ
from the previous 2,498 cases. Test four sizes and both input
distributions per method with GCC and Rust. Use the two CPUs and
the same [direct order](trial_saved_update.py) as for development.

Use native worker votes on CPUs 0 and 2 at 2, 4, 8, 16, 32, 64, 128
and 256 ms. Repeat the **entire** native grid once, including the
controls. Compare both recordings and require all eight votes on
the same input to confirm a timeout across recordings. All inputs
must pass unanimously for a submission to pass. Keep mixed votes
separate. Estimate each input from one normal run with the same
parameters for every problem.

Report corrections and regressions at both input and submission
level, timing error factors, method order, metering CPU time and
the results of the first measurement on each CPU. The native
worker remains the reference. Do not change the sampler or clock
on the strength of these results.
