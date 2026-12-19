# When the faster algorithm changes with the input

[Footprint](FOOTPRINT.md) reproduced all **16 clear changes of winner**
on the Aonohako worker. It also kept the right winner in all 202 clear
comparisons where the same method stayed ahead. The worker could not
resolve another 366 comparisons. The 16 changes came from just eight
distinct pairs of executables.

## Hold the programs fixed

Each comparison uses two methods, one toolchain and two inputs. For
example, a [threshold counter](THRESHOLDS.md) can scan an array for
each query or sort once and use binary search. Test both executables
on two queries, then on 512 queries with the same array. A switch
requires the right winner at **both** endpoints. This checks whether
one meter can change its prediction as the work changes.

[trial_switches.py](trial_switches.py) verifies that the control and
candidate share the registered grid. It checks the two executable
hashes at both endpoints and counts each four-case comparison once.
For sizes and query counts, [trial_growth.py](trial_growth.py)
verifies the adjacent pairs and selects the smallest and largest
values with the other parameters fixed. For orders, layouts, ranges
and other axes it uses the registered pairs. A switch at the endpoints
does not locate a break-even point or detect all intermediate switches.

Both native references use the same subset. All four cases must be
[available to the worker](TRIAL_LIMITS.md) and complete on both CPUs
in all three runs at the batch's highest limit.

* On each CPU use the mean of the last two worker runs for
  `worker_later` and the median of the seven later direct child times
  for `timer_later`. Score the references separately.
* At **each** input both CPUs must agree on the faster method and
  the slower one must take at least 1.25× as long on each CPU.
  Otherwise that reference leaves the comparison unresolved.
* The first readings of the worker, direct timer, control and
  candidate need only agree on a strict order across CPUs. Any tie
  or split prediction loses the comparison. Getting both orders
  backwards also loses, even if the prediction captured the change.

## Results on the two clocks

The two campaigns reused the earlier native observations. Of 676
comparisons for [Traffic](TRAFFIC.md) and 680 for Footprint, 96 in
each campaign fell outside the worker inputs. None were censored.
The four extra comparisons from the [array problems](ARRAYS.md)
remained unresolved on each reference. Both campaigns faced the
same clear changes.

| Candidate | Reference | Eligible | Unresolved | Correct changes | Correct unchanged | Pairs with every change correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Traffic | Worker | 580 | 362 | 16/16 | 200/202 | 8/8 |
| Footprint | Worker | 584 | 366 | 16/16 | 202/202 | 8/8 |
| Traffic | Direct | 580 | 287 | 21/21 | 269/272 | 8/8 |
| Footprint | Direct | 584 | 291 | 21/21 | 272/272 | 8/8 |

Traffic predicted a change where the winner stayed the same once on
the worker reference and twice on the direct reference. On each
reference it also favored the wrong method at both ends of one
unchanged comparison. Footprint corrected these errors. The first
native worker readings against the later worker times got 16/16
changes and 202/202 unchanged comparisons. The first direct readings
against the later direct times got 18/21 and 268/272. All seven direct
misses involved a tie or split between CPUs.

| Input change | Worker switches | Direct switches |
| --- | ---: | ---: |
| Ranking order | 1 | 1 |
| Echo length | 3 | 3 |
| Closure layout | 5 | 8 |
| Threshold query count | 4 | 4 |
| Equal-key range | 2 | 3 |
| Equal-key input size | 1 | 2 |

Two examples show why both endpoints and the executable hashes matter.

* For threshold queries at both 131,072 and 524,288 elements, scanning
  won at two queries and sorting won at 512. GCC and Rust each
  reproduced this pattern on both clocks. These four changes use two
  executable pairs.
* For [equal keys](PAIRCOUNTS.md) in Rust with 524,288 draws, the
  frequency table won at 524,288 possible keys and sorting won at
  16,777,216. The control picked the table twice. Traffic and Footprint
  both recovered the switch on both clocks.

The final column groups changes by unordered pair of binary hashes.
It credits a pair only when every clear switch for that pair was
correct. The comparisons share inputs and programs, and the two clocks
observe much of the same work. These counts measure behavior on this
sample. A correct change can still have the wrong speed ratio, the
wrong [fastest toolchain](FOUR_BUILDS.md) or the wrong
[time-limit decision](TRIAL_LIMITS.md).

## Reproduce

Run from the Durante root on the archived observations. In each
reference section, `details` lists the clear switches. Each pair of
winner indices refers to the two inputs in order. A zero selects the
first method and a one the second. A null denotes no agreed winner.
The `readings` counts include unchanged comparisons as well.

```sh
python3 -B -m experiments.locality.trial_switches --traffic > traffic-switches.json
python3 -B -m experiments.locality.trial_switches --footprint > footprint-switches.json
python3 -B -m unittest experiments.locality.test_trial_switches
```
