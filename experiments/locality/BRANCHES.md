# Branch history and scattered writes

Branches picked the faster method in **32 of 35** clear comparisons
on six new problems. At the 20 limits where exactly one method
finished, it picked the sole finisher only **seven** times. In all
13 other decisions it let both methods pass.

The experimental client has SHA-256
`325968a21c0c402e8c22ea5c3970910de820d33ac8264fc82a7b861ee770e670`.
All measurements use the same [prices](model.json). The client
receives no problem identifier, reference time or deadline.

## First measurements on six new problems

We fixed the client before measuring these two batches. Each problem
has six inputs, two methods and two compilers. The [worker](TRIAL_LIMITS.md)
completed all 144 cases at 2,048 ms. At this limit the reference on
each CPU is the mean of its two later native times. We compare the
first estimate on that CPU with its reference.

A clear order requires a gap of at least 25% in the same direction on
both CPUs. A correct order only requires picking the faster method on
both. Ratios and times count estimates within a factor of 1.30 on
both CPUs across **all** pairs and cases. The last column counts missed
timeouts among decisions with four unanimous later native votes.

| Problem | Clear orders | Method ratios | Times | Missed timeouts / decisions |
| --- | ---: | ---: | ---: | ---: |
| [Canvas](CANVAS.md) | 5/5 | 5/12 | 2/24 | 5/188 |
| [Packs](PACKS.md) | 7/7 | 8/12 | 0/24 | 0/190 |
| [Inverses](INVERSES.md) | 6/6 | 7/12 | 8/24 | 1/192 |
| [Mirrors](MIRRORS.md) | 5/5 | 11/12 | 6/24 | 2/192 |
| [Opcodes](OPCODES.md) | 2/5 | 6/12 | 0/24 | 8/190 |
| [Prefixes](PREFIXES.md) | 7/7 | 7/12 | 0/24 | 7/190 |
| Total | 32/35 | 44/72 | 16/144 | 23/1,142 |

At eight limits from 16 through 2,048 ms the two CPUs supplied 6,912
native runs. Ten of 1,152 decisions lacked unanimity. Both candidate
schedules matched 1,119 of the remaining 1,142 with no extra timeouts.
The paired v15 control had the same decision and sole winner counts.
The first native votes on CPUs 0 and 2 matched 1,137 and 1,140
decisions and recovered 19 and 18 sole winners respectively.

The [direct launches](TRIAL_CLOCK.md) use the median of the seven
later native runs per CPU. Branches got 38/40 clear orders, 43/72
ratios and 43/144 individual times. Across four estimates per case,
72 cases were identical and 122 stayed within 1% of their minimum.
Instrumentation took 35.77 CPU seconds against 33.32 for the paired
control (+7.37%).

## Assembly controls

These five studies cover 84 cases. They test the mechanisms separately
and stay outside the six-problem totals.

* [Gates](GATES.md) checks whether a short, repeated conditional
  branch pattern can earn a lower cost. The meter still overcharges
  a small shuffled sequence and misses the indirect dispatch effect
  in Opcodes.
* [Tiered](TIERED.md) checks a selection whose next iteration reads
  a previous result. Branches got all six buffer orders. The
  [Stages](STAGES.md) loop uses adjacent writes. The estimate barely
  changes with distance there.
* [Copies](COPIES.md) compares MOV and LEA for a register copy.
  [Issue](ISSUE.md) checks the cost of independent additions alongside
  a carried dependency. The estimate still misses some of the cost
  of a multiply chain in a wide loop.

## Earlier programs

Replaying the 75 earlier studies gave 3,220 direct cases. Four
estimates agreed exactly in 1,853 cases and stayed within 1% in
3,152. The client used 1,114.57 CPU seconds against 1,044.68 for
its paired control (+6.69%). The separate [older comparisons](CANDIDATES.md)
retain both missed Milan timeouts.

Of these earlier studies, 47 problems also have worker votes. On
those 1,468 cases Branches got 394/399 clear method orders, 452/734
ratios and 528/1,468 times. Its two schedules matched 10,931 and
10,932 of 11,370 unanimous decisions and recovered 245/357 sole
winners each. Including the six new problems gives 426/434 clear
orders and 252/377 sole winners across 53 problems. Only the six
new problems measure transfer here.

## Offline replay

From the Durante root, use `--grids` for Canvas and Packs and
`--challenges` for the other four problems. The summary also includes
the earlier studies and assembly controls.

```sh
python3 -B -m experiments.locality.trial_worker --grids
python3 -B -m experiments.locality.trial_limits --challenges
python3 -B -m experiments.locality.trial_replay --challenges
python3 -B -m experiments.locality.phase_summary --branches --brief
```
