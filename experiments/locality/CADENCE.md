# Separating scans from scattered row reads

[Tracking the loop period](https://github.com/seo-rii/durante/commit/855f46d18a262881687e9dc4bcd733155b586037) corrected two of
14,014 settled deadline predictions on both CPUs and both repetitions.
Both changes concerned the wide tries that motivated the experiment.
The Rust version still missed the timeout at 64 ms. Keep native
verdicts for grading.

## What went wrong with distance

The [copied row client](ROWS.md) can follow a loaded row number into
the next iteration. A long jump between rows can alternate between
two small sets of cache lines. It can also alternate between two
sequential scans moving in opposite directions. Charging for every
long jump overstates both costs.

The [first patch](probe/origins.patch) tracked the starting offsets
of jumps by signed distance and by 1 MiB region. It allowed 4 KiB
of motion per elapsed sample in a region. Two advances in the same
direction could cap a read at four cycles. It also raised the charge
for cold, far reads where two prior visits demonstrated movement at
the same site and width.

We tested that rule on 34 existing assembly controls. We then added
[12 cases](row_interleave.py) alternating between two halves of the
table. Over one circuit every row contributes exactly twice to the
absolute distance, positively for the upper half and negatively for
the lower half. Permuting either half preserves that sum. The tests
use ordered pairs, shuffles inside 64-row tiles and independent
shuffles of both halves. Each runs with 9- and 15-byte rows in a
single block and with a separate loop latch.

On the ordered 9-byte split loop, the first candidate predicted
443.828 ms on CPU 1 against a native median of 27.593 ms. The worst
error on the 12 cases rose from 5.10× to **16.09×**. Keep this patch
as a counterexample.

## Counting trips per row

The [second candidate](https://github.com/seo-rii/durante/blob/14b7e112f269cbb13cdec724b74a2212658c730b/client/README.md#L478)
uses the length of a trip, including the confirmed latch, and the
number of instructions since the previous sample in a region. If
two successive advances in the same direction require the same
integral number of trips per row, from 1 through 256, apply the scan
cap. A partial match can retain the old charge. The client keeps
the earlier signed-distance check. Only cold, far row reads with
evidence of movement can receive the larger charges. The formula
uses no problem, compiler, input name or deadline.

For both experiments the control is the same copied row build.
Each set of measurements has its own native timings. For each
input take the larger of the two CPU errors. The error is the ratio
of the larger time to the smaller. Each cell below compares the
control with the candidate from **that run**.

| Detector and inputs | Median error | Worst error | Within 1.30× |
| --- | ---: | ---: | ---: |
| Distance, 34 original | 2.657 → 1.871 | 7.411 → 2.996 | 1 → 6 |
| Distance, 12 interleaved | 4.044 → 2.074 | 5.103 → 16.085 | 1 → 2 |
| Distance, 24 automaton | 1.598 → 1.597 | 10.782 → 10.780 | 6 → 6 |
| Period, 34 original | 2.557 → 1.736 | 6.662 → 3.002 | 2 → 3 |
| Period, 12 interleaved | 4.469 → 1.405 | 5.008 → 2.360 | 1 → 4 |
| Period, 24 automaton | 1.623 → 1.622 | 9.529 → 9.530 | 3 → 3 |

The original cases comprise [six copied rows](copied_rows.py),
[twelve multiplied row indices](row_walk.py) and
[sixteen permutations of eight regions](row_motion.py).
The 12 interleaved cases informed the second design. On the same
ordered split loop the second candidate predicted 32.17 ms against
27.88 and 27.52 ms. Native timings were noisy on the shared host.

The [four-symbol automaton](automaton.py) exposed a separate
failure. No predicted global-to-local slowdown came within 1.30×
of the native ratio in either run, across 12 contrasts per CPU.
The Rust row-major program on 1,048,576 globally reachable states
had a native median of 166.805 ms on CPU 2 in the second run. Both
clients predicted about 17.5 ms. Changing the charge cannot help
when a computed index hides the dependency entirely.

## Fixed deadline and cost checks

The [entry protocol](ENTRY.md#experiment) ran 256 executables on
491 inputs from 64 problems. Each direct client ran twice per CPU
on 1,964 executable/input pairs, with opposite orders on CPUs 0
and 3. Both use the live page on the v15r1 runtime. Compare all
four readings per client. The first reading on each CPU supplies
the timing score. Use the same worker projection throughout.

We matched 1,804 cases to existing worker votes by binary, input
and output. For timing, use the mean of four later native readings
at the largest registered deadline for each problem. That deadline
was 256 ms for 1,116 cases from 30 problems and 2,048 ms for 688
cases from 31 problems. For each of the eight deadlines on that
problem, use the four later votes at that limit. Exclude the 418
split decisions. The two experiments
agreed on which settled predictions went from four wrong to four
right. None went from four right to four wrong.

| Wide trie, 262,144 keys | Native mean | Copy, CPU 0 | Period, CPU 0 | Recovered timeout |
| --- | ---: | ---: | ---: | ---: |
| GCC | 137.557 ms | 49.803 ms | 69.707 ms | 64 ms |
| Rust | 130.919 ms | 31.101 ms | 50.360 ms | 32 ms |

On **each CPU** in the second experiment the first prediction
matched 13,795 of 14,014 settled decisions, with 92 missed timeouts
and 127 extra timeouts. Neither client's repeated prediction crossed
a settled deadline. On the 1,804 timing comparisons, the count
within 1.30× on both CPUs rose from 1,378 to 1,380. The largest error
fell from 4.211× to 3.205×. The latter was an ordered records input.

| Comparison | CPU 0 child seconds | CPU 3 child seconds | Combined change |
| --- | ---: | ---: | ---: |
| Copy → distance | 466.467 → 477.654 | 459.958 → 460.954 | +1.31% |
| Copy → period | 472.041 → 470.917 | 481.061 → 482.123 | −0.01% |

The sums include all 15,712 launches per comparison. They cover
executable startup, instrumentation, execution and reporting. The
second difference is too small to claim a speedup.

## Replay

Run these commands from this checkout. Use new output files.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_origins > origins.json
python3 -B -m experiments.locality.row_origins > controls.json
python3 -B -m experiments.locality.trial_automaton > transfer.json
python3 -B -m experiments.locality.trial_cadence > cadence.json
for arm in origins cadence
do
  python3 -B -m experiments.locality.trial_counters "$arm" > "$arm.jsonl"
done
```

Each export contains 16,272 metered readings. It excludes the
native runs. Both Go clock calculations and the neighboring
millisecond deadline checks agreed under the default, v15 and
v15r1 builds. See the [Go replay command](ENTRY.md#replay-and-collect).

For fresh captures, follow the [client build instructions](ROWS.md#fresh-capture)
for the copied row source, the copied row source with the first
patch, and the second candidate. Use two equal-length library paths
per comparison. For the first experiment the first three modules
above capture the three sets separately. For the second use
`trial_cadence --cohort paired` on CPUs 0 and 3, and
`--cohort controls` and `--cohort transfer` on CPUs 1 and 2, with
the [same capture arguments](ENTRY.md#replay-and-collect). Each
control or transfer case has four native executions before the
four metered ones and four afterwards. Compare the first reading
of each client to the median of the eight native runs on that CPU.
The replay checks the executable, inputs, output digests, schedule,
timers and client identities. For assembly cases every counter
except `load_delay_x4` must agree.
