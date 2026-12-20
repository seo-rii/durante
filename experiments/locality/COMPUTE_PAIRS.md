# Can a paired update share a sample with a compute cost?

## Plan before timing ballots and rectangle sums

[Integer memory operands](INTEGER_OPERANDS.md) still missed all eight
submission timeouts on drift and coverage. In the drift binaries, two
loads and two stores met the address checks. The encoded read count
also carried a shift cost. Comparing that entire word with the number
of instructions rejected the sample.

Use the low byte when the only other fields are a compute tag and a
nonzero cost. Continue charging the original cost. Keep the same
branch callback, address checks, distance bands, clocks and prices for
every input. Both direct clients use the v15r1 runtime. Neither client
replaces the installed worker.

| Direct client | SHA-256 |
| --- | --- |
| Integer memory operands | `6506c9eeec0dc9aa626a9ec7206004023bc8313b9b905852335837b80f1024df` |
| With compute metadata | `4babfdc040d0fcf642ac0cef2829540c68ac1bb9796f136d77e5109da2a350d3` |

The development set includes keyslots, rainfall, credits, drift and
coverage. We also inspected the three change problems in the pilot.
Report all [earlier results](JUDGE_GRID.md) separately from the
[transfer inputs](trial_compute_pairs.py). Preserve the original
71-problem comparison and the selection for its repeat.

* [Ballots](ballots.py) accumulates the absolute lead in the district
  that just reported. Keep both candidates' totals or only their
  difference. The vote sequence stays fixed as the district order
  changes from sequential to scattered.
* [Rectangle sums](rectsum.py) queries a fixed grid using a summed-area
  table or a prefix per row. Restrict the queries to the middle or
  allow them anywhere. This is a control for read-heavy code.

Keep all 64 inputs across both problems, including any builds without
qualifying pairs. Verify that all eight binaries and sixteen inputs
differ from the earlier 2,434 cases. Do not change the clients, prices
or cutoffs after seeing the results.

Use the [original voting rules](PAIRED_UPDATES.md#tests-of-transfer).
The worker runs on CPUs 0 and 2 with eight limits from 2 to 256 ms.
The direct clients run on CPUs 1 and 3 in both orders. Report median
and p95 timing factors, counts within 1.30×, corrections and new
errors for both individual limits and complete submissions, and total
metering CPU time. Keep split native votes separate. Only native
worker runs at the actual limits determine the reference verdicts.

Replay all 2,252 earlier direct cases with worker references for 2,092.
Report the [selected limits](WINDOWS.md) separately. Check all four
direct estimates against the [second native recording](JUDGE_GRID.md)
on the six problems with the largest installed errors.
