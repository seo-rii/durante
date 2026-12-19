# Measuring indirect jumps and calls

The [local command](TRIAL_RUN.md) can run the Dispatch client on one
unmodified Linux x86-64 executable. It charges for changes in the
destinations of sampled indirect jumps and calls. The guest never
supplies a problem name. The new observations go into the existing
`activity.load_delay_x4` counter. The price table and the
[worker projection](PROJECTION.md) are the same for every problem.

## Counting work

A sampled block of up to 32 instructions can end in a register or
indexed-memory indirect jump or call. Observe the successor PC. Look
for two more visits to the same site within eight block entries each.
The visits must have the same instruction count and transfer mark.
A new sample or incomplete trace discards the pending observations.

For three destinations A, B and C, index a per-thread table by the
low four bits each of A and B. A hit requires the same site and C.
The client stores up to three consecutive matches in each slot.
The table has 256 entries. The delays below are model parameters.

| Observed destinations | Nominal cycles |
| --- | ---: |
| A = B = C | 3 |
| A differs from B, B = C | 19 |
| B differs from C, third matching prediction or later | 8 |
| Other changes | 35 |

The client adds the charge at thread aggregation, within the existing
delay cap. It does not log addresses or advance the regular sampler
for the extra observations. Different destinations can share a slot.
Alignment therefore matters. The [assembly controls](DISPATCHES.md)
hold instruction counts and answers fixed while changing placement
and predictability. Dispatch placed 89 of 96 times within 1.30×
on both CPUs, up from zero for Short. This experiment motivated the
client design, so keep it separate from the [three new problems](UNSEEN.md).

## Matched comparison

Use the bare [Short](SHORT.md) and Dispatch builds in [trial_meter.py](trial_meter.py)
with the original registered release runtime. A separate
[backported build](PR_RUNTIME.md) has its own identity. Each panel
covers the same executable, input and output for both clients.

* 58 problems and 1,820 executable/input combinations, including
  cases where the binary input cannot be sent through the worker.
* Two CPUs, eight fresh native runs and two runs per client on each
  CPU. This gives 43,680 launches. The first observation for each
  client supplies the prediction. Repeats measure stability.
* The 1,708 worker-compatible cases include the 1,660 historical
  calibration cases and 48 density cases. Both clients are scored
  against the same worker votes and time targets.
* Use [trial_dispatch.py](trial_dispatch.py) for raw estimates, the
  earlier affine comparison, CPU costs and repeatability. Its
  `*_projected` labels preserve the historical affine baseline.
  Use [trial_projection.py](trial_projection.py) for the current
  conversion. Its `paired` output reports both clients with the
  same omitted-group clocks, then with the final frozen clock.

Earlier attempts using a five-second host watchdog timed out under
CPU contention. The paired run uses a separate, pinned 60-second wall
timer for **every** native, Short and Dispatch launch. The child still
has six CPU seconds, a 1 GiB address-space limit, a 1 MiB file-size
limit and no core dump. The parent still records the child's own
`wait4` resource usage. Each panel records the source digest, binary
digest and wall timeout. The reader rejects a five-second timing
record in the paired archives. The CLI timer, previous archives,
assembly controls and worker deadlines retain their original settings.

We checked the effect of repeating the measurement on the panels
that had finished with the shorter watchdog. There were 53 such
panels on CPU 0 and 48 on CPU 2. Every matched row had the same
case, client and output hash. The median factor between paired native
CPU readings was 1.059 on CPU 0 and 1.070 on CPU 2.

| Client | Matched meter runs | Same counters | Worker times within 1% | Same ceiling in ms | Worst factor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short | 6,528 | 4,165 | 6,462 | 6,509 | 1.041 |
| Dispatch | 6,528 | 4,147 | 6,459 | 6,502 | 1.040 |

The largest changes for both clients occurred on the dispersed Rust
histogram in `colors`. Different host loads and address layouts
can affect these measurements. The comparison excludes every
incomplete five-second panel and cannot isolate the effect of the
watchdog itself. Only the complete 60-second campaign contributes
to the results below.

## Measurement cost and raw estimates

For each executable, input and CPU, take the median of eight native
runs. These medians sum to 82.638 CPU seconds for one complete pass
of 3,640 measurements. Compare each client's CPU total over the same
cases with that reference. The stability columns compare all four
Milan estimates for each case, including both CPUs and repeats.

| Client | First pass CPU | Both passes CPU | First / native | Mean / native | All equal of 1,820 | Within 1% | Worst spread |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Short | 464.560 s | 929.554 s | 5.622× | 5.624× | 1,074 | 1,711 | 1.046× |
| Dispatch | 463.122 s | 924.374 s | 5.604× | 5.593× | 1,071 | 1,711 | 1.041× |

The two-pass Dispatch total was 99.44% of Short. This small difference
on a shared host gives little evidence of a speed change. A projection
changes the predicted CPU duration. It does not recover the CPU spent
measuring it.

Among the 1,708 worker-compatible cases, the raw Milan estimates put
565 Short times and 581 Dispatch times within 1.30× on both CPUs.
Of 854 method ratios, 529 and 534 met that threshold. Both predictions
agreed with the native winner on 457 and 459 of 465 clear pairs.
The raw estimates do not include the worker conversion.

## Predictions against native worker runs

For the 55 historical problems, reuse the 24
[Writeback calibration folds](PROJECTION.md#fitting-and-validation).
Each held-out prediction uses the clock that excluded the problem's
entire batch. The final clock used all 55 problems for calibration.
The client design was informed by earlier runs on these programs.
The [three new problems](UNSEEN.md) are a separate test.

Use the worse error factor across CPUs 0 and 2. Count an order only
if both predictions agree with the common native winner. Clear pairs
had a gap of at least 1.25× on both CPUs.

| Reading | Times within 1.30× of 1,660 | Median | p95 | Ratios within 1.30× of 830 | Order of 732 | Clear order of 446 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First native run | 1,434 | 1.121 | 1.454 | 641 | 629 | 437 |
| Short, held out | 1,060 | 1.221 | 1.894 | 581 | 652 | 438 |
| Dispatch, held out | 1,072 | 1.217 | 1.845 | 585 | 653 | 440 |
| Short, final | 1,089 | 1.210 | 1.855 | 586 | 653 | 439 |
| Dispatch, final | 1,099 | 1.207 | 1.808 | 590 | 654 | 441 |

With the held-out clocks, 1,597 Dispatch cases had all four projected
times within 1% of one another. Yet the [wide Rust trie](PREFIXES.md)
on CPU 0 took 186.084 ms against a prediction of 20.596 ms. Both
clients missed this case by a factor of about nine.

The next table uses 12,894 settled case/deadline combinations. Both
ends counts the cases where the prediction correctly classified
the closest settled timeout and finish. A submission passes only
if all its inputs pass. A split set has both passing and failing
submissions at the same deadline. Matching it requires getting all
four programs right. Slashes separate CPU 0 and CPU 2.

| Reading | Missed timeout | False timeout | Both ends of 1,130 | Submissions of 1,698 | Exact split sets of 71 |
| --- | ---: | ---: | ---: | ---: | ---: |
| First native run | 23 / 35 | 34 / 33 | 1,078 / 1,067 | 1,689 / 1,682 | 68 / 64 |
| Short, held out | 94 / 94 | 126 / 127 | 953 / 952 | 1,646 / 1,646 | 51 / 51 |
| Dispatch, held out | 86 / 86 | 128 / 128 | 957 / 957 | 1,651 / 1,651 | 51 / 51 |
| Short, final | 88 / 89 | 115 / 115 | 965 / 964 | 1,648 / 1,648 | 52 / 52 |
| Dispatch, final | 81 / 81 | 117 / 117 | 968 / 968 | 1,653 / 1,653 | 52 / 52 |

Dispatch corrected two clear order errors on `opcodes`. It still
reversed one smaller input there, one pair on `tails`, three on
`tickets` and one on `merges`. For the 385 method/limit pairs in
which exactly one method finished, it identified the sole finisher
317 times on each CPU. Short got 313 and 312 right. The improvement
did not extend to the number of exact split sets.

Among four programs per input, the held-out Dispatch choice was
fastest on both CPUs for 223 of 415 inputs and within 10% for 312.
Short achieved 221 and 309. The worst choice fell from 3.78× the
best time on `opcodes` to 2.41× on `screens/1024/padded`. Summing
the input times per problem, Dispatch picked the fastest of the
four on 32 of 55 problems and Short on 31.

The two [density problems](PAGE_POLICY.md) supplied no data for
calibration. Both clients placed 36 of 48 times and 17 of 24 ratios
within 1.30× under the final clock. Both missed nine timeouts
out of 372 settled decisions and matched none of the three split
sets. Holding Dispatch counters fixed and replacing the native
targets with the two page-policy runs changed the number of times
within 1.30× to 28 under the default policy and 26 with small pages.
These runs illustrate how much the target itself can change.

### Choosing a program for repeating opcodes

On the 3,145,728-element repeating sequence, Short picked the GCC
table on both CPUs. The table took 3.60× and 3.78× as long as the
fastest build. Dispatch picked the Rust switch on both. Times below
are milliseconds on CPU 0 / CPU 2. The predictions use each client's
first report and the final common worker clock.

| Program | Later worker mean | Short | Dispatch |
| --- | ---: | ---: | ---: |
| GCC switch | 13.242 / 12.229 | 7.212 / 7.212 | 14.131 / 14.131 |
| GCC table | 36.889 / 36.011 | 6.543 / 6.543 | 36.090 / 36.090 |
| Rust switch | 10.254 / 9.531 | 6.590 / 6.587 | 13.630 / 13.646 |
| Rust table | 34.069 / 33.307 | 7.101 / 7.132 | 36.932 / 36.958 |

Dispatch still overestimated the Rust switch by more than 30% on
both CPUs. With the same opcodes shuffled, the GCC switch took
32.660 / 35.060 ms. Short predicted 7.222 ms and Dispatch predicted
34.920 ms on both CPUs. No problem or input label selected a price.

## Reproduce

Set `DR` to the original registered `drrun`. The two bare library paths
must have equal lengths. Use new output names and one panel directory
per CPU. A resumed capture validates every finished panel before use.

```sh
for cpu in 0 2; do
  taskset -c "$cpu" python3 -B -m experiments.locality.trial_dispatch \
    --cpu "$cpu" --drrun "$DR" --base "$SHORT" --plus "$DISPATCH" \
    --directory "$OUT/panels-$cpu" --capture "$OUT/dispatch-cpu$cpu.json.gz"
done
```

To read the registered measurements, run these commands from Durante.

```sh
python3 -B -m experiments.locality.trial_dispatch > dispatch.json
OPENBLAS_NUM_THREADS=1 python3 -B -m experiments.locality.trial_projection > projection.json
python3 -B -m experiments.locality.trial_view --dispatch comparison.html
python3 -B -m experiments.locality.trial_counters dispatch > counters.jsonl
python3 -B -m unittest experiments.locality.test_{dispatches,trial_dispatch,trial_view}
```

To check the 15,904 counter records, run this from Aonohako with
`COUNTERS` set to the absolute path to `counters.jsonl`. The stream
includes both clients on the main panel, the assembly controls and
the three new problems. All records matched the Go implementation.

```sh
AONOHAKO_TEST_DURANTE_COUNTERS="$COUNTERS" go test -count=1 -tags durante_v15 \
  -run '^TestV15Counter' ./internal/durante/reference
```
