# CPU time and deadline decisions

[Footprint](FOOTPRINT.md) matched 8,007 of 8,382 unanimous worker
decisions on CPU 0. It estimated only 422 of 1,084
individual CPU times within a factor of 1.30 on both CPUs. Most
deadlines leave room for substantial timing error. At limits where
exactly one of two methods finished, Footprint reproduced both
decisions in 184 of 277 comparisons.

## Measured duration

A case is one executable and input. The [worker comparison](trial_worker.py)
requires three native finishes on each of CPUs 0 and 2 at the highest
limit for that case. All 1,084 cases qualified. On each CPU the mean
of the second and third times is the reference. The shorter of these
two means determines the row, with the lower endpoint included. For
example, two means of 31 and 35 ms place the case in the 8 to 32 ms row.

Each count requires the first reading on **each** CPU to fall between
its own reference divided by 1.30 and its reference multiplied by 1.30.
The four readings are a native worker run, a native run under the
[child timer](TRIAL_CLOCK.md), the direct v15 control and Footprint.
The last column gives the median of the individual Footprint estimates
divided by the corresponding worker means, pooling both CPUs. Values
below one indicate underestimation.

| Shorter mean in ms | Cases | Worker | Child timer | Control | Footprint | Median ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 to <2 | 60 | 53 | 0 | 30 | 30 | 0.885 |
| 2 to <8 | 584 | 513 | 103 | 167 | 213 | 0.745 |
| 8 to <32 | 361 | 331 | 243 | 107 | 154 | 0.792 |
| 32 to <128 | 66 | 61 | 43 | 10 | 18 | 0.676 |
| 128 to <512 | 11 | 9 | 6 | 4 | 5 | 0.623 |
| 512 and up | 2 | 2 | 0 | 2 | 2 | 0.837 |
| All | 1,084 | 969 | 395 | 320 | 422 | |

The worker includes sandbox setup. Even the direct native timer
missed the 1.30 bound in all 60 cases in the shortest band. Only
13 cases reached 128 ms on both CPUs. The two hits in the final
row give little evidence about longer programs.

## Actual deadlines

The [worker schedules](TRIAL_LIMITS.md) used eight limits per case,
doubling from 2 through 256 ms for 972 cases and from 16 through
2,048 ms for 112 others. Three native votes per CPU at each limit
gave 52,032 worker launches and 8,672 case and limit combinations.
For each combination the [scorer](trial_duration.py) reserves the
first vote per CPU for comparison and checks the four later votes.
It counts disagreements separately. Where both grids include a
limit, the table adds the counts for their disjoint cases.

Timeouts are the unanimous timeout decisions. A miss means Footprint
predicted a finish for a timeout. An extra means it predicted a
timeout for a finish. An estimate equal to the limit passes.
The last column counts correct sole winners among paired methods
with opposite unanimous outcomes at that limit. The same pair can
qualify at several limits.

| Limit in ms | Unanimous | Split | Timeouts | Missed | Extra | Sole winners |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 914 | 58 | 894 | 132 | 4 | 12/13 |
| 4 | 884 | 88 | 571 | 70 | 4 | 40/59 |
| 8 | 897 | 75 | 345 | 65 | 4 | 43/61 |
| 16 | 1,034 | 50 | 186 | 48 | 5 | 41/68 |
| 32 | 1,072 | 12 | 78 | 28 | 1 | 28/45 |
| 64 | 1,078 | 6 | 20 | 5 | 0 | 9/12 |
| 128 | 1,083 | 1 | 13 | 6 | 0 | 4/9 |
| 256 | 1,084 | 0 | 6 | 2 | 0 | 4/6 |
| 512 | 112 | 0 | 2 | 0 | 0 | 2/2 |
| 1,024 | 112 | 0 | 2 | 1 | 0 | 1/2 |
| 2,048 | 112 | 0 | 0 | 0 | 0 | 0/0 |
| All | 8,382 | 290 | 2,117 | 357 | 18 | 184/277 |

The first Footprint estimate on CPU 0 supplies the table. The first
estimate on CPU 2 missed one more timeout at 2 ms. The first native
worker votes matched 8,344 and 8,327 decisions respectively. The
direct control matched 7,858 and 7,857. Limits up to 8 ms accounted
for 267 of the 357 misses on CPU 0.

The [margin analysis](GROWTH.md) reserves each grid's highest limit
to measure distance from the other limits and requires correct
decisions on **both** CPUs. Footprint matched 5,459/5,465 unanimous
decisions with at least a twofold margin and 296/501 in the closest
band. That distance requires independent native measurements and is
available only during evaluation.

## Comparing the same cases

On the 1,044 cases shared with [Traffic](TRAFFIC.md), the first
Footprint estimates on CPU 0 matched 7,717/8,075 unanimous decisions,
up from 7,687. The net gains were nine at 2 ms, five each at 4, 8
and 16 ms, and six at 32 ms. Correct sole winners rose from 167 to
180 out of 270. These earlier cases informed development.

The 40 [new array cases](ARRAYS.md) contributed 307 unanimous
decisions. Footprint matched 290, missed 17 timeouts and recovered
four of seven sole winners. All calculations use the same clock
for every problem and limit.

## Reproduce

Run from the Durante root with the registered archives. These commands
score existing measurements offline.

```sh
python3 -B -m unittest experiments.locality.test_trial_duration
python3 -B -m experiments.locality.phase_summary --footprint --brief
python3 -B -m experiments.locality.phase_summary --traffic --brief
```

Omit `--brief` for JSON. In [phase_summary.py](phase_summary.py),
`combined.duration` uses lower endpoints in milliseconds and
`combined.by_limit` uses actual deadlines. Subtract Footprint's
`worker.arrays` counts from its combined counts for the shared-case
comparison. The short-grid `worker.all` already includes
`worker.previous` and the latest short batch.
