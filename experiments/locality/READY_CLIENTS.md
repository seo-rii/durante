# One client across ten problems

Earlier studies compared successive client revisions on different
groups. Combining their best results would allow the revision to
depend on the problem. This comparison fixes one pair for every
input and asks how much of the gap remains.

## Plan before measuring the full pair

Use every target-ready problem with two native rounds on both grids.
This includes [deletions and square counts](trial_links_grid.py),
[placement and maximum sums](trial_routing_sum.py),
[last owners and shortest spans](trial_owner_span.py),
[membership and graph queries](trial_ids_steps.py) and
[joins and pair counts](trial_join_pairs.py). The earlier reuse
study does not have both grids on this server. The original
[75 problems](CLIENT_HISTORY.md) have a different reference build.
Keep those results separate.

These ten problems are a retrospective check. Several helped
identify missed memory dependencies. Keep the independent results
from each revision's original study separate from this comparison.

* Run the installed v15r1 library and the full
  [experimental client](https://github.com/seo-rii/durante/commit/5f3992c24b0a7f6edaeb78e6b306d46de846f648)
  under the same v15r1 engine. Keep the live clock, ASLR, equal
  library path lengths, original sampling settings and frozen
  worker clock. Verify the libraries and all registered binaries,
  inputs and outputs. Apply the same conversion to every case.
* Use [all five schedules](trial_ready_clients.py) on CPUs 4 and
  6. Reverse case order and exchange ABBA and BAAB on the second
  CPU. Collect four native controls on each side. The 7,680 direct
  launches include 1,280 per library and 5,120 native controls.
  Report child CPU time, the median per-case cost relative to
  native execution, and the sensitivity of the total difference
  to resampling whole problems.
* Compare with the installed worker's reports separately. Use only
  the target-ready server on CPUs 0 and 2 for the native reference.
  The direct native controls measure cost and supply no verdicts.
  Retain each of the four estimates per client. At a given limit
  take the maximum over a submission's inputs at the same repetition
  index. A timeout requires a value strictly above the limit.
* Keep the eight original limits and the four intermediate limits
  separate. Retain timeouts in the native votes. Do not count the
  intermediate grid's 256 ms timing controls as new decisions.
  Pool by input first. A settled submission needs either one input
  with unanimous timeout votes or unanimous passes on every input.
  Two rounds timing out on different inputs can still leave the
  pooled submission unsettled.

Count unanimous misses, false timeouts, split estimates and mixed
native references. Identify gains and regressions that persist in
both rounds. Check whether a newly predicted timeout identifies
a confirmed late input. For the common clock question, also count
the fewest unanimous errors possible after applying one positive
multiplier or any nondecreasing function to all estimates, even
given every settled verdict. Use the [existing lower bound](trial_deadline_conflicts.py)
on the union as well as on each grid. These retrospective bounds
do not change the clock or select new prices.
