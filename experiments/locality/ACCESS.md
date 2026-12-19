# Memory layout, frequency tables and input buffering

We ran three new problems with [Rotation](ROTATION.md). Each has
two methods and two toolchains. [Transpose](TRANSPOSE.md) changes
the distance between rows, [equal keys](PAIRCOUNTS.md) changes the
size of a frequency table, and [bit streams](READCALLS.md) changes
how many bytes a read requests.

[Traffic](TRAFFIC.md) revisited the same binaries and inputs after
the [buffer](BUFFER_OPS.md) and [first write](TOUCHES.md) controls
exposed two sources of error. It uses a single library and the same
[price table](model.json) across all programs. The original native
times and worker votes stay fixed. This second comparison measures
the effect of the change on known cases. The controls have a separate
score and contribute no cases to the tables below.

## Direct CPU measurements

The [child timer](TRIAL_CLOCK.md) measured each of 60 executable
and input combinations eight times on each of CPUs 0 and 2. Each
campaign added two runs per client on each CPU, or 480 instrumented
launches. We compare the first reading on each core with the median
of its seven later native runs. Both readings must pass independently.

Of 30 method pairs, 27 had the same faster method on both cores.
We call the gap clear when it reached 1.25× on both. The ratio and
time columns require agreement within a factor of 1.30 in either
direction, including pairs without a clear winner.

| First reading | Agreed order | Clear order | Method ratio | Time |
| --- | ---: | ---: | ---: | ---: |
| Native | 22/27 | 20/21 | 20/30 | 46/60 |
| Rotation | 22/27 | 17/21 | 16/30 | 19/60 |
| Traffic | 26/27 | 21/21 | 18/30 | 28/60 |

Traffic recovered three Rust table orders and one GCC read order.
On changes of input within a build, both candidates got 45/46 clear
orders right. Traffic still underestimated the advantage of buffering.
It could select the right reader while missing all six speed ratios.

For **36/60** cases each candidate gave identical times across all
four readings. The largest divided by the smallest was at most 1.01
in 58 cases with Rotation and 59 with Traffic. The Traffic runs cost
17.58 CPU seconds against 16.66 for their paired control, a 5.6%
increase. This includes startup. The two campaigns had different
control times, so their raw CPU totals cannot isolate a speed change.

## Aonohako worker

The [worker](TRIAL_LIMITS.md) ran the same programs natively at
2, 4, 8, 16, 32, 64, 128 and 256 ms. Three runs per core gave 2,880
votes. All 60 cases completed at 256 ms. The time reference on each
core is the mean of the two later runs there. The first votes at
each limit are tested against the four later votes when unanimous,
which leaves 459 of 480 decisions. The last two columns show
separate first readings on CPUs 0 and 2.

| First reading | Agreed order | Clear order | Method ratio | Time | Decisions of 459 | Sole winner of 42 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Worker | 25/26 | 19/19 | 26/30 | 54/60 | 458 · 458 | 42 · 42 |
| Rotation | 21/26 | 16/19 | 18/30 | 27/60 | 415 · 415 | 8 · 8 |
| Traffic | 25/26 | 19/19 | 24/30 | 35/60 | 448 · 447 | 37 · 37 |

At 42 combinations of input, toolchain and limit, just one method
finished. Traffic predicted both would pass in four of them and
both would time out in one. Across individual decisions Traffic
missed 9 and 10 timeouts and added two on each core.

At lower limits, both Traffic predictions matched 306/306 unanimous
decisions where the two 256 ms reference times were at least 2×
from the deadline on the same side. Rotation matched 283. In the
closest band each candidate matched 14/20. The four later trials disagreed on
21 more decisions in that band, leaving no reference verdict.

## Offline replay

Run from the Durante root. The first three commands report Rotation
on the original cases. The script isolates the same worker batch
from the Traffic replay. It also reports the direct results of the
two controls. All four commands read recorded measurements.

```sh
python3 -B -m experiments.locality.trial_replay --access
python3 -B -m experiments.locality.trial_worker --access
python3 -B -m experiments.locality.trial_limits --access
python3 -B - <<'PY'
from experiments.locality import phase_replay as replay, phase_summary as summary

campaign = replay.TRAFFIC
data = [replay.read(cpu, campaign) for cpu in replay.trial.CPUS]
access = replay.score("access", data, campaign)
work = summary.worker_score([(summary.limits.ACCESS, access)], campaign)
print(access["aggregate"]["plus"], summary.agreement(access["panels"]))
print(work["times"], work["decisions"]["plus"], work["margins"])
for name, panel in replay.score("system", data, campaign)["panels"].items():
    for axis, result in panel["arms"]["plus"].items():
        if isinstance(result, dict) and "thresholds" in result:
            print(name, axis, result["stable"], result["thresholds"]["200"])
PY
```
