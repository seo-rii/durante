# Can one ordinary sample distinguish two scattered updates?

## Protocol before timing the two new problems

The [key layout experiment](KEYSLOTS.md) showed a case where the
installed worker gave identical reports for opposite native verdicts.
We inspected the four compiled loops after seeing those measurements.
Three had no address at block entry. Both the address recovery and
the extra distance check below were developed on those examples.
Keep their scores separate from evidence on other problems.

Use the same engine, v15r1 prices, public worker conversion and
sampling schedule throughout. The only experimental changes are
in the direct clients. Their measurements cannot authorize a verdict.
The Aonohako worker stays on its installed client. Retain ASLR and
the default dispatch. Do not use a problem name, input or language
to choose a counter or time conversion.

| Direct client | Source commit | SHA-256 of libdurante.so |
| --- | --- | --- |
| Signed loop | [6cd66e3](https://github.com/seo-rii/durante/commit/6cd66e3db40e138cd0a357b44b2f8e7b18874668) | `28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a` |
| Recover one address | [4521d88](https://github.com/seo-rii/durante/commit/4521d881d668c3c9876b9f77a14de05a1edd7c8f) | `c3939c625d21e15f0166146b497883b81bf8e7eb90756f74541989f23391e2cb` |
| Also check motion | [62bce98](https://github.com/seo-rii/durante/commit/62bce98755db17f1807d3e834b3b38e2eadc60d0) | `95dd94838ca2ac4a50a2a5c8f93a23ac538bbd41674777610f75a8d0d337d712` |

For a conditional block with two scalar stores, match each destination
to a preceding load of the same width at the same address expression.
Only saved registers that survive through the branch can describe a
read at its successor. The first experiment supplies one missing
observation. The second uses both expressions and keeps any regular
observation already made at entry. It applies the existing indexed
distance bands after two consecutive long moves at one site, when the
current line is absent from the recent history. Fields less than 64
bytes apart share the charge. Neither version inserts a new callback
or reads application memory.

## Tests of transfer

Freeze the motion client before running the [registered comparisons](trial_update_pairs.py).
Use the signed loop client as the reference for every change. Run
the address-only comparison on keyslots only. Retain the installed
worker estimate as a separate reference on each eligible case.

* [Rainfall](rainfall.py) accumulates the preceding reported intensity
  times the elapsed interval at each weather station. Two 32-bit
  fields store the previous time and intensity. Compare packed and
  separate fields under cyclic and random visits. The oracle walks
  the events in reverse.
* [Credits](credits.py) totals the sum of squared balances after
  each transfer. One implementation updates the total at each step.
  Another weights each change by the number of subsequent balances
  it affects. The oracle sums each account's constant-balance
  intervals. Compare destinations among 16 hubs with destinations
  across all accounts.

Each problem uses four sizes, two visit patterns, two methods and
C++ and Rust. Check that the 64 cases share no binary or input with
any of the 2,306 previous cases. Include all cases even when a compiler
generates no matching pair. Do not adjust the client after inspecting
the new results.

Use native worker launches at the eight deadlines doubling from 2
through 256 ms. Run three times on each of CPUs 0 and 2. Reserve the
first reading as a control. Require all four subsequent votes to
agree on a case. Any unanimous timeout decides a submission, while
acceptance requires every input to pass unanimously. Exclude mixed
decisions and count them separately. Take the four later CPU times at
256 ms for the native mean. Compare all four estimates per client at
each deadline. Report both corrected and newly wrong decisions.

On CPUs 1 and 3 collect the two direct clients in opposite orders
with two readings per client and four native controls on each side.
Compare the larger of the two first-reading error factors per case,
counts within 1.30×, submission errors and total metered CPU cost.
Report the two problems separately. A win on the development inputs
alone gives no evidence of transfer.

Repeat the direct comparison on all earlier paired, branch, nearest
XOR and change cases. The original paired comparison has no surrounding
native controls. Keep the original worker references for the eligible
inputs and retain all the direct runs for the cost comparison. Check
both the original deadline grid and the [two runs at selected limits](WINDOWS.md).
Do not add the deliberately selected limits to the ordinary grid.

## Results

**Keep native judging enabled.** The motion experiment recovered all
seven missed submission timeouts on keyslots. On rainfall and credits
all three clients missed the same nine. The [original plan](https://github.com/seo-rii/durante/commit/08b49e960ddf2621c2cac28e40e88c3d26d7dc3e)
was recorded before running those problems. None of these measurements
changed the installed worker.

### Development

On the gcc-split build at 32,768 keys the installed estimates for
dense and spread visits were both 5.995 ms. With motion they were
8.070 and 17.202 ms. All four predictions then agreed with the
native verdict at 16 ms for both inputs.

| Keyslots, 40 cases | Median factor | p95 | Within 1.30× | Input errors / 310 | Submission errors / 31 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Installed | 2.399 | 4.807 | 5 | 43 | 7 |
| Signed loop | 2.401 | 4.814 | 5 | 43 | 7 |
| Address | 1.807 | 3.501 | 7 | 27 | 4 |
| Motion | 1.343 | 2.007 | 18 | 9 | 0 |

Ten input decisions and one submission had split native votes.
The motion sample corrected 36 input errors and introduced two false
timeouts at 16 ms. Both involved spread visits with packed fields,
at 32,768 keys in C++ and 4,096 in Rust. Seven method comparisons
had a native gap of at least 1.25× on each CPU. Address recovered the
order in only two of them. Signed loop and motion got all seven right.

Count an error here only if all four predictions disagree with the
settled verdict. Each timing factor takes the larger of the two
first-reading errors relative to the four-run native mean, counting
underestimates and overestimates symmetrically. The two comparisons
shared 1,920 native and 160 installed runs. Each used its own signed
loop measurements, with the same counts and rounded factors above.
The address comparison consumed 14.880 versus 14.243 CPU seconds
and the motion comparison 14.720 versus 14.419.

### Transfer

The two independent problems contributed 3,072 native worker runs,
256 installed measurements and 1,536 direct runs including the native
controls. The three clients had the same counts in this table.

| Problem | Within 1.30× | Input errors | Split inputs | Submission errors | Split submissions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rainfall | 22 / 32 | 11 / 250 | 6 | 6 / 30 | 2 |
| Credits | 11 / 32 | 17 / 243 | 13 | 3 / 28 | 4 |

All 28 input errors were missed timeouts. The motion client used
23.218 CPU seconds against 23.134 for signed loop. Its median error
factor was 1.169 on rainfall and 1.522 on credits. The respective
95th percentiles were 3.220 and 4.056.

One failure on rainfall illustrates what the sample misses. With
1,048,576 stations the Rust split arrays took 15.07 ms for cyclic
visits and 47.23 ms for random visits. Motion predicted 10.40 and
10.39 ms. The compiled loop subtracts a memory operand directly.
The credits builds use an addition to a memory destination. The
matcher required separate move instructions for both reads and both
stores. These observations come **after** the transfer test.

### Earlier inputs

The [earlier comparison](trial_update_history.py) uses 92,352 original
native runs and 7,696 installed receipts on 1,924 cases. CPU cost
also includes all 160 direct-only cases. In 18,592 direct launches,
including the surrounding native controls, the metered runs consumed
882.533 seconds for signed loop and 883.196 for motion, up 0.08%.

| Original submission limits | Settled | Split | Installed errors | Signed loop errors | Motion errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 61 problems | 1,886 | 66 | 57 | 55 | 55 |
| Branch layout | 29 | 3 | 5 | 2 | 2 |
| Nearest XOR | 30 | 2 | 1 | 1 | 1 |
| Linehaul, suffix order and room keys | 93 | 3 | 7 | 7 | 7 |

The original 61 problems included 14,014 settled input limits.
Signed loop missed all four votes on 217 and got two of four right
on two others. Motion missed 218 and got all four right on the rest.
No original input or submission went from four right to four wrong,
or vice versa, between these two direct clients.

The [selected limits](WINDOWS.md) add two native recordings with
53,136 launches. Require the same input to time out on all eight
held-out runs to confirm a timeout. Among the 110 selected submissions,
the installed worker was wrong on 69, right on 14 and had 27 mixed
native references. Signed loop and motion were each wrong on 67 and
right on 15, with one further case right on three of four predictions.
Both also missed 43 of 275 settled decisions among the other builds
and passed all 192 controls. These limits were selected for suspected
errors and stay separate from the original grid.

## Replay

Run from the repository root. Both reports include the direct library
digests and exact CPU totals. The first also lists all four estimates
and all four native times for each case.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_update_pairs \
    experiments.locality.test_trial_update_score experiments.locality.test_trial_update_history
python3 -B -m experiments.locality.trial_update_score > update-score.json
python3 -B -m experiments.locality.trial_update_history > update-history.json
python3 -B -m experiments.locality.trial_counters row-updates > update-counters.jsonl
```
