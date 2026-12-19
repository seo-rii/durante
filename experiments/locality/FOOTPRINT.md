# Repeated writes and table initialization

On the [three problems first measured with Traffic](TRANSFERS.md),
Footprint identified the only method to finish at 31 of 32 separating
deadlines. [Traffic](TRAFFIC.md) found 18. On the [two new problems](ARRAYS.md),
Footprint found four of seven, even though it got all nine clear method
orders right. The remaining three deadlines separated the same two
sorting methods on different input sizes.

## One fixed client

The [client](trial_meter.py) SHA-256 was
`226bacc04d2e7c5b40aefed0d10fde7615122bbd621540a2ca06906938e3d1a7`.
It keeps the [v15 prices](model.json), sampling positions and delay
budget. Neither the problem nor the deadline selects a rule.

* A loop may compare a word in memory and then mark it. It may also
  keep a pointer computed with LEA after losing the index. Both forms
  can identify an update when the read and write addresses match.
* To estimate how many pages receive writes, keep one page tag per
  bin at each sampled site. Count the occupied bins on every probe
  and record matches. After more than three matches, cap the page
  estimate at the cumulative occupied count divided by the number
  of matches beyond three. Frequent reuse lowers the cap. A biased
  sequence of addresses can still distort it.
* Allow register operations before a dense initialization store if
  they leave the address unchanged. A later pass over that area
  avoids a second charge for page allocation.
* After an indirect lookup, a conditional branch can take the same
  path for 32 visits with little movement between targets. In that
  case, omit the extra comparison wait. The loads still count.

## Earlier cases

The [scattered writes control](SCATTER.md) helped shape the change.
Each loop below performs 262,144 updates in a 64 MiB allocation.
The selected pages span at least 60 MiB even in the smallest set.
Times are in milliseconds. The native columns give medians of the
last seven runs on CPUs 0 and 2. The two CPUs gave identical estimates.

| Pages | Address | Native | Traffic | Footprint |
| ---: | --- | ---: | ---: | ---: |
| 16 | Indexed | 1.15 · 1.26 | 46.32 | 1.78 |
| 16 | Pointer | 1.15 · 1.27 | 1.74 | 1.78 |
| 16,384 | Indexed | 57.34 · 71.08 | 49.19 | 49.19 |
| 16,384 | Pointer | 58.82 · 71.26 | 1.74 | 49.19 |

Across adjacent page counts, Footprint detected all eight twofold
slowdowns and kept the other 12 comparisons below twofold on both
CPUs. Traffic detected none of the eight. On the three earlier
problems, the [direct timer](TRIAL_CLOCK.md) gave 18 clear method
orders and 34 clear orders across adjacent inputs. Footprint matched
18 and 34 respectively, up from 12 and 31 with Traffic.

## First exposure

We froze Footprint before measuring 40 cases of daily visits and
integer sorting and 24 [assembly cases](GATHER.md). On the two
programs it matched the worker's method ratios within a factor of
1.30 on 14/20 pairs. Only 6/40 individual times met that test.
It missed 17 of 307 unanimous decisions, each time predicting a
finish where the worker timed out.

The assembly loop reads a sequential list of keys. Each key selects
a word from a separate table. With 64 scans over shuffled targets
in 16 MiB and a constant branch outcome, Footprint predicted 54.41 ms
against 13.52 and 13.39 ms natively. With ordered targets in 128 KiB
and mixed outcomes, it predicted 6.82 ms against 13.98 and 14.33 ms.
The first case allows several reads in flight. The second exposes
the cost of changing branch outcomes. A [separate repeat](ARRAYS.md)
under lighter load kept the large error on shuffled targets.

Neither changing target order alone nor moving to an adjacent
table size produced a twofold native gap. Footprint kept only
8/12 order comparisons and 10/16 size comparisons below twofold
on both CPUs. It detected one of the two actual twofold slowdowns
from changing branch outcomes.

## Aonohako worker

The worker collected 52,032 native votes on 1,084 cases from 31
problems. Every case finished at its highest limit. Compare the
first reading on each CPU with the mean of its last two native
times there. A clear order requires the same faster method by at
least 1.25× on both CPUs. Ratios and times must fall within a
factor of 1.30 on both. [Installed v15](INSTALLED.md) uses 4,336
ordinary worker measurements. The direct control uses the installed
source built locally without the installation stamp.

Keep each [deadline grid](TRIAL_LIMITS.md) separate. Score a decision
where all four later votes agree and a sole winner where two methods
receive opposite unanimous decisions at the same limit. The final
columns show separate scores for CPUs 0 and 2.

| Reading | Clear order | Method ratio | Time | Decisions of 8,382 | Sole winners of 277 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native | 279/282 | 445/542 | 969/1,084 | 8,344 · 8,327 | 264 · 260 |
| Installed v15 | 276/282 | 335/542 | 330/1,084 | 7,859 · 7,859 | 116 · 116 |
| Direct control | 275/282 | 336/542 | 320/1,084 | 7,858 · 7,857 | 116 · 116 |
| Footprint | 282/282 | 367/542 | 422/1,084 | 8,007 · 8,006 | 184 · 184 |

Footprint missed 357 and 358 timeouts and added 18 on each CPU.
Where both reference times were on the same side of a lower
deadline by a factor of at least two, both readings matched
5,459/5,465 decisions. In the closest group they matched 296/501.

## Repeatability and cost

The two direct clients repeated 49 earlier studies on 2,596 cases.
The three new studies brought the total to 2,660. Footprint's four
estimates per case were identical in 1,519 cases. The largest was
within 1% of the smallest in 2,607. Including startup, Footprint
used 972.60 CPU seconds against 915.59 for the paired control
(+6.23%). Its cost was 4.91× the corresponding mix of native medians.

On the [separate 480 cases](CANDIDATES.md), Footprint recovered
221/234 agreed method orders and 125/151 sole winners on each pass.
It found 65/65 twofold slowdowns and 17/24 fourfold slowdowns.
Both historical passes matched all 624 unanimous Milan decisions,
with 12 split decisions excluded. In the last group 173/187 times
met the original 30% test on both boots. These comparisons reuse
earlier references. The native worker still decides the verdict.

```sh
python3 -B -m experiments.locality.phase_summary --footprint --brief
python3 -B -m experiments.locality.trial_view --footprint footprint.html
python3 -B -m experiments.locality.trial_switches --footprint
python3 -B -m experiments.locality.trial_ranking --footprint --brief
```
