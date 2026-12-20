# Register multiplies at block entry

Keep the existing entry path. Across 64 problems the proposed change
used **803.469 instead of 801.800 child CPU seconds**. On the 55
problems outside the initial screen the change was +0.09%. Both
clients gave the same first prediction of whether each of 14,014
settled deadlines would be exceeded on each of two CPUs.

## Experiment

The [patch](probe/multiply.patch) allows a register MUL or IMUL before
a full arithmetic flag writer within the first four instructions. This
can replace an eight-instruction entry with a three-instruction entry.
A multiply alone leaves some flags undefined. Memory operands, LOCK,
flag readers and a late overwrite cannot qualify a block this way.
The patch includes the SDK tests and stays outside the ordinary build.

An exploratory comparison of 29 cases favored the multiply change
over two alternatives that also considered shifts or rotates. That
comparison used four repetitions on each CPU. It covered some cases
from affine, ledger, edits, thresholds, pursuit, prefixes, districts,
hullarea and runlength. We set aside **all 220 cases** of those nine
problems when checking whether the improvement generalized.

The [replay](trial_entry.py) uses the [copied row](ROWS.md) client
as the control. Both libraries were bare release builds on the
v15r1 runtime. Each of the 256 executables ran on its registered
inputs with the live page enabled. Each child had to complete with
the expected stdout digest, valid uninterrupted counters and matching
live and final reports. Neither client supplies a worker receipt.

Sort the 1,964 labels by the SHA-256 digest of the UTF-8 label.
CPU 0 alternated ABBA and BAAB with A as the control. CPU 3 ran
the list backwards and swapped A and B for each label. The two
CPUs share a host with ASLR enabled. We kept every reading, including
slow startups. The timer charges launch, execution and report writes.
The builds, input generation and Python replay are outside the timer.

## CPU cost

Each sum includes both readings per client. For quantiles divide
the candidate sum by the control sum separately for each case.
Use the median and the nearest ranks for the two tails.

| CPU and group | Cases | Control s | Candidate s | 5th percentile | Median | 95th percentile | Faster cases |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0, all | 1,964 | 404.083 | 405.761 | 0.933 | 1.003 | 1.077 | 888 |
| 3, all | 1,964 | 397.717 | 397.707 | 0.939 | 1.004 | 1.066 | 854 |
| 0, other 55 problems | 1,744 | 323.437 | 324.267 | 0.938 | 1.003 | 1.077 | 788 |
| 3, other 55 problems | 1,744 | 316.971 | 316.746 | 0.942 | 1.004 | 1.065 | 753 |

Across both CPUs, user time rose from 696.415 to 699.082 seconds
and system time fell from 105.385 to 104.387 seconds. On thresholds
the cost fell by 5.9% and 7.9%. On affine it rose by 16.6% and 8.9%.
These measurements include changes in generated code layout. They
do not isolate the cost of a single instruction.

## Decisions and variation

The 1,804 programs and inputs with archived Aonohako votes matched
by binary, stdin and expected answer. We excluded 418 of 14,432
decisions because the four later native executions disagreed. Each
client's first reading on each CPU matched 13,794 of 14,014 remaining
decisions. It missed 93 timeouts and predicted 127 extra ones.
Changing clients changed zero of these decisions. Repeating the same
client changed one decision per CPU and client.

Identical verdicts do not imply identical counters. For each case
compare the adjacent runs of different clients in both orders. Also
compare the two runs within each client. This gives 3,928 pairs per
comparison per CPU. On CPU 0 all eight counter fields matched in
2,441 pairs between clients and 2,443 pairs within a client. On CPU 3
the counts were 2,407 and 2,399. Over all 1,964 cases at powers of
two from 1 to 2,048 ms the worker estimate changed sides four times
between clients and six times within clients on each CPU. This
separate grid includes cases without native worker votes.

## Replay and collect

From this Durante checkout run the commands below. Save the vectors
at a new path and pass their absolute path to the
[Aonohako comparison](https://github.com/seo-rii/aonohako/commit/5a14ffd27f5ca4b47eaa219b55c9a9fc1f3b3334).

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.trial_entry > entry.json
python3 -B -m experiments.locality.trial_counters entry > entry.jsonl
```

From Aonohako, with `COUNTERS` pointing at that file, run

```sh
AONOHAKO_TEST_DURANTE_COUNTERS="$COUNTERS" go test -count=1 -v -tags durante_v15r1 \
  ./internal/durante/reference -run '^TestV15Counter'
```

All 15,712 vectors reproduced both estimates in nanoseconds, both
rounded millisecond values and the adjacent positive deadline decisions
under the default, v15 and v15r1 Go build settings.

For new measurements use a separate clean checkout of the
[control source](https://github.com/seo-rii/durante/commit/aaa5453286af754b92caf6715426068eb2ef82e1).
Use the [release build commands](ROWS.md#fresh-capture) before and
after applying `probe/multiply.patch` from this directory with
`git apply` at the control checkout root. Copy the resulting libraries
to equal-length paths ending in `base.so` and `plus.so`. The script
checks both digests and the v15r1 launcher, core and runtime manifest.

From the experiments checkout, set `DRRUN` to the v15r1 launcher,
`CLIENTS` to the directory containing the libraries and `OUT` to an
existing results directory. Use new output names. Each capture rebuilds
and verifies the registered programs and inputs before timing.

```sh
for cpu in 0 3; do
  taskset -c "$cpu" python3 -B -m experiments.locality.trial_entry \
    --cpu "$cpu" --drrun "$DRRUN" --base "$CLIENTS/base.so" --plus "$CLIENTS/plus.so" \
    --capture "$OUT/entry-cpu$cpu.json.gz"
done
```
