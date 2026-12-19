# Predicting indirect jumps and calls

The [Dispatch client](DISPATCH.md) brought **89 of 96** assembly
cases within a factor of 1.30 of the native median on both CPUs.
[Short](SHORT.md) had none. In all 96 cases the two clients reported
the same instructions, activity and locality apart from
`activity.load_delay_x4`. Both repeats on both CPUs produced identical
time estimates for each client.

## What changes in the program

[One static executable](dispatches.S) visits 2,097,152 handlers per run.
It reads a tape of 256 or 8,192 three-bit indices. The tape always
selects handler zero, cycles through eight handlers, repeats each four
times, or shuffles the balanced sequence. Each handler adds its index
plus one to a running sum and adds the new sum to a second accumulator.
The program writes both totals. The [generator](dispatches.py) computes
the answer from the sums for a single pass and an arithmetic series.
The [test](test_dispatches.py) independently unpacks the bytes, walks
every visit and checks the linked instructions and handler addresses.

Each tape runs with a jump or call through an indexed table entry,
a register loaded from the table or a register load after a range
check. Aligned and shifted versions use the **same transfer site**.
In the former the handlers have identical low four address bits. In
the latter the eight offsets are distinct. For fixed tape size and
addressing mode, all layouts, tape patterns and transfer forms retire
the same number of instructions. Counts across the panel range from
18,876,359 to 25,228,327.

The study tests a hypothesis motivated by the opcode program and
informed the client design. Treat it as a controlled experiment.
Independent worker comparisons are reported [separately](UNSEEN.md).

## Matched results

On each CPU, each input had eight native runs and two readings per
client under the same [child timer](TRIAL_CLOCK.md). These 2,304
launches compare raw Durante time with direct native time. No worker
conversion enters these measurements. A ratio is within a factor of
1.30 when the larger of predicted and observed ratios divided by
the smaller is at most 1.30 on **each** CPU.

| Measure | Short | Dispatch |
| --- | ---: | ---: |
| Median absolute factor | 3.870 | 1.071 |
| 95th percentile | 6.868 | 1.347 |
| Worst factor | 7.357 | 1.392 |
| Aligned vs shifted ratios | 36/48 | 44/48 |
| Jump vs call | 45/48 | 48/48 |
| Short vs long tape | 48/48 | 48/48 |
| Fixed vs cyclic | 0/24 | 20/24 |
| Cyclic vs blocks of four | 6/24 | 24/24 |
| Cyclic vs shuffled | 12/24 | 21/24 |
| Table entry vs register | 32/32 | 32/32 |
| Register vs range-checked | 32/32 | 32/32 |

For a cyclic tape of 256 entries using a memory-indirect call,
aligned native medians were 21.131 and 21.222 ms. Shifting the
handlers gave 9.975 and 9.719 ms. Short predicted 3.113 ms in both
layouts. Dispatch predicted 20.017 and 7.245 ms. Six of the seven
remaining misses were shifted cyclic calls. The seventh was a
shifted, range-checked jump on the longer blocked tape. All seven
estimates were low. The low-bit history is a heuristic for target
predictability. These tests cannot identify the processor's predictor.

## Replay

Run from the Durante root. The first command checks the registered
binary, case order, answers, and all observations. With GNU binutils
available the tests also build and execute the assembly.

```sh
python3 -B -m experiments.locality.dispatches > dispatches.json
python3 -B -m unittest experiments.locality.test_dispatches
```

For fresh runs on Linux x86-64 set `DR` to the registered drrun,
`BASE` to Short and `PLUS` to Dispatch. Use equal-length absolute
library paths, ASLR and access to CPUs 0 and 2. Save to a new path.

```sh
python3 -B -m experiments.locality.dispatches --capture fresh-dispatches.json.gz \
  --drrun "$DR" --base "$BASE" --plus "$PLUS"
```
