# Do cheaper block entries reduce metering CPU time?

**None of the nine changes qualified for a larger run.** Skipping
work at publication reduced total CPU time by 6.11% in the second
round, but increased it by 1.31% in the first. The pooled saving
was 1.99%, with a 95% interval extending to a 5.50% increase.

## Three changes on the saved-address client

Apply each patch separately to the [saved-address client](SAVED_UPDATES.md)
at [1292f1e](https://github.com/seo-rii/durante/commit/1292f1ecd1a7cd7324e120b598bbfa41572b76db).
Keep the [v15r1 runtime](V15R1.md#reproduce-the-installation-and-schedules),
ASLR, sampling schedule, prices and worker time conversion fixed.

* [GPR](probe/entry-gpr.patch) uses the contiguous x86-64 register
  numbers to classify 16-, 32- and 64-bit operands during translation.
  Byte registers still use the SDK. The mapping agreed with the SDK
  on 74 operands in both inline and library modes.
* [Byte](probe/entry-byte.patch) reads the high byte of the updated
  counter from thread-local storage. This replaces a byte swap and
  register extraction, shortening the path that preserves flags
  from eight instructions to seven. The patch updates the replay
  test's instruction count.
* [Publish](probe/entry-publish.patch) goes straight to scheduling
  when the work publication threshold arrives before a sample is
  due. It relies on pending successor checks forcing a zero deadline.

All three passed the callback boundary tests. The byte and publication
patches also passed the emitted entry replay tests. One publication
replay timed out and passed on rerun with the same binary.

For a wider check of the GPR patch, decode the `.text` sections of
280 registered executables with DynamoRIO. Split at control transfers,
system calls, interrupts and 64 instructions. Skip one byte on a
decode error. Both clients produced the same descriptor and saved
operand records over 59,984,955 instructions in 12,828,429 blocks,
including 2,857,868 with auxiliary data. The two record streams had
SHA-256 `ffabce678aac6282b798c9f18b15675a80496ae5c467afbd6a5570fac80a9251`.
This linear scan skipped 287 bytes and can miss blocks starting at
branch targets inside a decoded sequence. It checks the register
mapping on these sequences only.

## Paired costs

Each round used the same 64 build and input combinations for
[rainfall and credits](PAIRED_UPDATES.md#tests-of-transfer) on CPUs
1 and 3. Cases alternated between ABBA and BAAB, with A the control
and B the patch. CPU 3 ran the cases in reverse order and started each
with the opposite client. Four native runs preceded and four followed
each group. Costs include child user and system CPU time for 3,072
metered launches. The 6,144 native controls stay outside the ratios.

Compare each patch with its own control in the same row. Negative
changes mean lower CPU cost. The median and win count use one ratio
per case after summing all its runs. The interval covers the change
in total CPU time.

| Patch | Round | CPU seconds, control → patch | CPU 1 | CPU 3 | Total | Median | Wins / 64 | 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GPR | First | 27.450 → 27.368 | +2.44% | −2.89% | −0.30% | −0.40% | 34 | −5.93% to +5.18% |
| GPR | Second | 29.859 → 29.806 | +1.57% | −1.87% | −0.18% | +1.20% | 27 | −6.15% to +6.23% |
| GPR | Both | 57.309 → 57.174 | +1.98% | −2.36% | −0.23% | +0.14% | 32 | −4.22% to +3.76% |
| Byte | First | 28.532 → 30.107 | +9.39% | +1.71% | +5.52% | −0.004% | 32 | −1.79% to +13.15% |
| Byte | Second | 27.057 → 27.255 | −0.50% | +1.94% | +0.73% | +1.24% | 28 | −6.44% to +7.97% |
| Byte | Both | 55.589 → 57.362 | +4.58% | +1.82% | +3.19% | +3.24% | 26 | −2.53% to +9.15% |
| Publish | First | 35.363 → 35.826 | −1.49% | +3.83% | +1.31% | −0.36% | 33 | −11.15% to +14.80% |
| Publish | Second | 28.295 → 26.565 | −2.71% | −9.47% | −6.11% | −2.36% | 43 | −11.24% to −0.74% |
| Publish | Both | 63.658 → 62.391 | −2.04% | −1.94% | −1.99% | −1.44% | 33 | −9.15% to +5.50% |

Require at least 1% less CPU on each core, a median ratio below one,
a negative upper endpoint and no changed deadline decisions between
clients. Only the second round of the publication patch met all
four conditions. The first round and the combined result failed.

Resample 64 cases with replacement 10,000 times using NumPy seed 0.
Keep both CPUs, clients and all repetitions together per case. The
2.5th and 97.5th percentiles describe sensitivity to the case mix.
Load on the shared host can still differ across rounds.

## Counter checks and replay

Raw counters agreed in 637 of 1,536 pairs between clients and 640
of 1,536 repeat pairs within clients. Differences affected instruction
counts and activity. No estimate crossed a deadline in either comparison
at the twelve powers of two from 1 through 2,048 ms. This checks
agreement between direct estimates. Native verdict accuracy remains
a separate question.

## One short circuit on the lookup client

Apply the [fourth patch](probe/entry-lookup.patch) separately to
the [lookup client](GATHER_STORE.md) at
[d550754d](https://github.com/seo-rii/durante/commit/d550754de2d0072920c0dcbded48c4ca22a47bcf).
Once the update and chain cases are handled, all remaining tags
require the lookup bit. Return the ordinary read count immediately
when it is clear. Both versions decoded the same 26,738,688 words
in each SDK mode. The compiler did emit a conditional jump over the
remaining tests. The function grew from 1,306 to 1,332 bytes.

Use the same cases, order, resampling and acceptance criteria with
this new control. The [two rounds](lookup-cost.json.gz) added 1,024
metered launches and 2,048 native controls.

| Round | CPU seconds, control → patch | CPU 1 | CPU 3 | Total | Median | Wins / 64 | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 30.019 → 29.652 | +6.63% | −8.37% | −1.22% | −1.88% | 39 | −8.78% to +7.08% |
| Second | 29.330 → 29.948 | +3.97% | +0.36% | +2.11% | −0.34% | 33 | −6.09% to +11.09% |
| Both | 59.349 → 59.599 | +5.30% | −4.09% | +0.42% | −0.66% | 33 | −4.79% to +5.88% |

The per-CPU totals moved in opposite directions. Counters matched
exactly in 210 of 512 pairs between clients and 211 of 512 pairs
within clients. Neither comparison changed a deadline decision.
Keep the original decoder.

## Repeating a sampled stream

The [indexed client](INDEXED_STREAM.md) at
[2506e48b](https://github.com/seo-rii/durante/commit/2506e48b241f9145f9f002196f33b486cebfdd3c)
sometimes decodes the same memory operands on a sample and its
immediate successor. The [stream patch](probe/entry-stream.patch)
reuses a decoded stream on a self-loop when the program counter,
instruction count, descriptor and entire raw entry agree. Require
the same raw and decoded fields at the original sample too. Finish
the branch and any paired update first. A new regular sample still
performs the full calculation.

The [callback check](probe/check-entry-stream.c) ran 34 entries
with each SDK mode. It compared the thread, saved registers, TLS
and history tables at the same addresses, excluding only the
added descriptor. Five entries skipped the second decode in
each mode. The remaining entries used the original path. The
checks include a saved index, a spill, different raw operands,
writeback, restart and a table lookup.

Run the [two rounds](stream-cost.json.gz) on CPUs 4 and 6 in
opposite orders on the same 64 cases. Keep the same acceptance
criteria. The 1,024 metered launches had 2,048 native controls.
These CPUs shared physical cores with another measurement and
the host experienced memory pressure during the second round.
Compare only the paired measurements within this experiment.

| Round | CPU seconds, control → patch | CPU 4 | CPU 6 | Total | Median | Wins / 64 | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 42.402 → 40.156 | −3.95% | −6.58% | −5.30% | −6.69% | 37 | −12.17% to +2.06% |
| Second | 48.573 → 49.722 | +0.52% | +4.33% | +2.36% | +2.51% | 29 | −6.18% to +11.98% |
| Both | 90.975 → 89.877 | −1.50% | −0.92% | −1.21% | +0.16% | 31 | −7.22% to +5.40% |

The faster first round did not repeat. The median case got slightly
slower, the interval includes a slowdown and CPU 6 fell short of
the 1% threshold. Counters matched in 216 of 512 comparisons
between clients and 217 of 512 within clients. Neither comparison
changed a deadline decision. Keep the existing stream callback.

## Collecting store positions during translation

Apply the [write planning patch](probe/translation-writes.patch)
to the [guarded lookup client](https://github.com/seo-rii/durante/commit/1081e0d7bd7aaef159a5e69883b55428264afad3).
Its activity scan can identify memory writes while classifying
instructions. Remember up to eight writes and the number of remaining
instructions including the write. After emitting the entry and any
address saves, visit those writes in order. Keep the general insertion
loop for longer lists, metadata, emulation, system calls, REP and
other unsupported shapes. This only aims to reduce translation work.

The [translation check](probe/check-translation-writes.c) exercises
364 blocks in four combinations of trace construction and translation
flags. It replaces application instructions and runtime callbacks
with NOP markers before encoding. It also checks fallback arguments
for stores. The two clients produced identical byte and marker
streams with inline and library SDK accessors. Each pass covered
14,964 packed checkpoints, 40 store callbacks and 16 saved operands,
including eight saves at stores. The check does not execute the
application or callbacks. All 47 client replay tests and the two
boundary tests passed with the patch.

Use the same 64 cases and opposite CPU orders as the preceding
experiment. Both [rounds](writes-cost.json.gz) together contained
1,024 metered launches and 2,048 native controls. Compare within
the pair on each row, since shared host load varies between runs.

| Round | CPU seconds, control → patch | CPU 4 | CPU 6 | Total | Median | Wins / 64 | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 25.515 → 25.634 | −1.44% | +2.42% | +0.47% | +0.46% | 28 | −1.99% to +3.11% |
| Second | 26.414 → 26.446 | +1.16% | −0.91% | +0.12% | −0.71% | 35 | −3.28% to +3.57% |
| Both | 51.929 → 52.080 | −0.13% | +0.71% | +0.29% | +0.45% | 30 | −1.83% to +2.36% |

User CPU time increased from 42.308 to 42.393 seconds and system CPU
time from 9.621 to 9.687 seconds. Counters matched exactly in 213
of 512 comparisons between clients and 211 of 512 within clients.
Neither comparison crossed a deadline. The result does not support
adding the write list to the client.

## Calling shared functions through the global offset table

Build the [dependent access client](https://github.com/seo-rii/durante/commit/a1db5fecfa22f926577367c5b29f10341246edf0)
twice. Add `-fno-plt` only to the second Release build. With the
same SDK and compiler the two libraries had the same dynamic
dependencies and undefined symbols, immediate binding, RELRO and
a non-executable stack. Calls and jumps from `.text` to symbols
marked `@plt` fell from 2,883 to one in the disassembly. This counts
static sites. Each build passed the callback boundary tests.

Use the same two CPU orders (4 and 6), four controls on either
side, 64 cases and two rounds as the store experiment. No input
in the [first recording](plt-cost.json.gz) averaged 4 ms or less
over its 32 native controls. To check short inputs, keep that
threshold and repeat the test on all 64 [reuse cases](plt-reuse-cost.json.gz).
Keep the registrations and results separate. Each set contributes
1,024 metered launches and 2,048 controls.

| Cases | Round | CPU seconds, regular → option | CPU 4 | CPU 6 | Total | Median | Wins / 64 | 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Updates | First | 27.509 → 27.260 | −0.34% | −1.48% | −0.91% | −0.13% | 33 | −4.22% to +2.56% |
| Updates | Second | 27.181 → 27.405 | −0.44% | +2.10% | +0.83% | −1.48% | 36 | −2.26% to +4.23% |
| Updates | Both | 54.690 → 54.665 | −0.39% | +0.30% | −0.05% | −1.06% | 36 | −2.44% to +2.44% |
| Reuse | First | 26.386 → 25.781 | −1.53% | −3.06% | −2.29% | −1.13% | 38 | −5.26% to +0.49% |
| Reuse | Second | 23.175 → 23.093 | +0.22% | −0.92% | −0.35% | −0.97% | 37 | −1.16% to +0.55% |
| Reuse | Both | 49.561 → 48.874 | −0.71% | −2.06% | −1.39% | −0.90% | 38 | −2.94% to +0.08% |

The 22 short reuse cases cost **1.46% more** with the option
(−0.47% to +3.99%). Mean metering CPU time rose from 42.06 to
42.67 times native. The other 42 cases used 2.20% less (−4.10%
to −0.48%). For all reuse inputs together, user time went from
41.690 to 41.541 seconds and system time from 7.871 to 7.334 seconds.
Much of the pooled difference arose in system time. This evidence
does not establish that changing the call sequence reduced the cost
of short launches.

One of 512 cross-client comparisons on updates changed a decision.
In round two, CPU 4, the two estimates for
`rainfall/gcc-split/262144/random` were 16.092501 and 16.071701 ms
in the regular build and 15.958902 and 16.092501 ms with the option.
The option itself split at 16 ms. The eight native controls for
this block were all under 16 ms. No such changes occurred on reuse.
Keep the existing compiler options.

## Classifying integer opcodes during translation

Apply the [opcode table patch](probe/opcode-class.patch) to the
[byte cursor client](https://github.com/seo-rii/durante/commit/3c1b2cc7e7e308826e755510063aa62270a11571).
One table classifies 57 integer opcodes. The operand checks, control
flow conditions and floating-point issue intervals stay in place.
Both builds passed the callback and replay tests.

Use CPUs 4 and 6, the normal live clock, the v15r1 runtime and the
same ASLR and timer settings as the [paired schedules](trial_stride_pairs.py).
Run price and flow first, then depot and zone. Reverse that order for
the second round. Each round keeps both CPU orders and all eight
native controls per input on each CPU. The [archive](opcode-cost.json.gz)
contains 2,048 metered launches and 4,096 native controls.

| Round | CPU seconds, regular → table | CPU 4 | CPU 6 | Total | Median | Wins / 128 | Paired 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 53.427 → 53.922 | +1.23% | +0.64% | +0.93% | +0.07% | 63 | −0.44% to +2.42% |
| Second | 51.807 → 51.629 | −0.15% | −0.53% | −0.34% | −0.74% | 76 | −1.09% to +0.42% |
| Both | 105.234 → 105.551 | +0.54% | +0.06% | +0.30% | −0.38% | 73 | −0.50% to +1.14% |

The 54 cases at or below 4 ms of native CPU time cost 0.88% more
with the table. The other 74 cost 0.07% more. Across the twelve
powers of two from 1 through 2,048 ms, three decisions differed in
1,024 comparisons between clients and five in 1,024 comparisons
between repeats of the same client. Every disagreement was in the
price and flow group. The table failed the speed and decision checks.
Keep the original classification code.

## Shorter TLS stores at the sampling boundary

The [TLS offset patch](probe/tls-offset.patch) targets the
[byte cursor client](https://github.com/seo-rii/durante/commit/3c1b2cc7e7e308826e755510063aa62270a11571).
The live entry already saves RCX before the slow path. Load a common
segment offset into ECX and address the six 32-bit arguments relative
to RCX. Keep the original addressing for negative offsets and spans
crossing the signed displacement limit. The [encoding test](probe/tls-offset.c)
checked the register, segment, address and immediate of each store.
The argument sequence including the additional move shrank from 72
to 52 bytes. Both fallback cases stayed at 72 bytes.

Run both rounds on CPUs 1 and 3 with the same 128 inputs as the
opcode comparison. The [recording](tls-offset-cost.json.gz) includes
2,048 metered runs and 4,096 native controls.

| Round | CPU seconds, regular → compact | CPU 1 | CPU 3 | Total | Median | Wins / 128 | Paired 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 53.726 → 53.090 | −0.84% | −1.54% | −1.18% | −0.69% | 75 | −2.06% to −0.36% |
| Second | 57.072 → 56.672 | −0.67% | −0.73% | −0.70% | −0.38% | 72 | −1.78% to +0.37% |
| Both | 110.798 → 109.762 | −0.75% | −1.12% | −0.93% | −0.93% | 81 | −1.66% to −0.25% |

On the 50 cases averaging at most 4 ms natively, the pooled saving
was 0.53% (−1.41% to +0.37% change in CPU time). The other 78
cases used 1.07% less. The second round's overall interval includes
a slowdown, and CPU 1 missed the 1% threshold in both rounds.

There were four changed decisions in 1,024 comparisons between clients
and four in 1,024 between repeats. All were at 4 ms on
`pricebook/rust-prepriced/131072/global`. Estimates ranged from
3.986695 to 4.018152 ms. The same client can cross this limit
on a repeat, so these differences cannot establish an effect of
the new addressing mode on accuracy. Keep the existing entry.

## Reproduction

The [replay](trial_entry_cost.py) verifies the [archive](entry-cost.json.gz),
client identities, schedules, timers and answers. Run from the repository
root with NumPy available.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m unittest experiments.locality.test_trial_entry_cost
python3 -B -m experiments.locality.trial_entry_cost
python3 -B -m experiments.locality.trial_entry_cost --lookup
python3 -B -m experiments.locality.trial_entry_cost --stream
python3 -B -m experiments.locality.trial_entry_cost --writes --breakdown
python3 -B -m experiments.locality.trial_entry_cost --no-plt updates --breakdown
python3 -B -m experiments.locality.trial_entry_cost --no-plt reuse --breakdown
python3 -B -m unittest experiments.locality.test_trial_opcode_cost
python3 -B -m experiments.locality.trial_opcode_cost
python3 -B -m unittest experiments.locality.test_trial_tls_cost
python3 -B -m experiments.locality.trial_tls_cost
bash experiments/locality/probe/check-boundary-reads.sh "$SDK"
bash experiments/locality/probe/check-entry-stream.sh "$SDK"
bash experiments/locality/probe/check-translation-writes.sh "$SDK"
bash experiments/locality/probe/check-tls-offset.sh "$SDK"
```

The optional `--breakdown` flag gives user and system microseconds
for each client, CPU and round. Set `SDK` to the DynamoRIO 11.3.0
directory for the last four commands. Use a writable temporary
directory on disk. The checkout needs the lookup, indexed and
guarded and byte cursor commits in its Git object store. For the compiler comparison,
use the linked dependent access revision with the same Release
build as before, adding `-DCMAKE_C_FLAGS_RELEASE="-O3 -DNDEBUG -fno-plt"`
in a separate build directory for the second library.
