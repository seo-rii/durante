# Linked records with independent cursors

The [circuit experiment](PURSUIT.md) exposed six inversions. Traversing
four rings in turn let the CPU overlap memory accesses. Reading just one
link with its payload often stalled the entire computation. [Depth](DEPTH.md)
charged the four independent rings more in all six shuffled cases.

## Observation

The bare diagnostic client has SHA-256
`431547246c99be27cfde33722a1a303b8ffd8a99f19bab9e1f416245350ed25a`.
All programs still use the ordinary instruction clock, byte accounting,
sampling rate and [frozen prices](model.json). Neither the problem name
nor a compiler, input size or deadline is available to the sampler.

A pair of 32-bit reads in one eight-byte record can supply both an
integer payload and the next index. Check that the index survives
until the next boundary and feeds a read from the same table. A helper
can store a cursor in memory. Two existing thread-local slots preserve
the input and result registers until the call returns. When the same
helper alternates up to four cursor addresses, the observed result must
still match on the next call to the original cursor.

A serial chain reaching across 8 MiB can expose a longer wait than
interleaved chains. Account for work already charged and carry any
clipped delay from an unrolled chain to the thread total. The upper
bound of 2,048 units per sampled block still applies. See
[Spokes](SPOKES.md) for a check with a fixed number of links.

## First measurements

[Ledger](LEDGER.md) and [Tallies](TALLIES.md) added 48 programs and
inputs. On these problems Cursors recovered 18/18 clear method orders
against later direct runs and 17/17 against later worker measurements.
Against the worker it placed 5/24 ratios and 22/48 durations within
a factor of 1.30 on both CPUs. It matched 351/370 agreed decisions
and 9/14 sole winners. In particular, widely dispersed records can
be frequently reused. The [Resident study](RESIDENT.md) investigates
this error using the same measurements as development data.

## One client on 36 problems

The worker ran 57,792 times. Each comparison uses the first observation
against the two later native readings on each CPU. Clear orders require
a lead of at least 25% in the same direction on both CPUs. The ratio
and duration columns include close races. Four later votes must agree
to define a reference decision. Pairs of decision counts are for CPU 0
and CPU 2 respectively.

| First observation | Clear orders / 325 | Ratios within 1.30× / 602 | Durations within 1.30× / 1,204 | Decisions / 9,306 | Sole winners / 308 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Worker CPU | 322 | 490 | 1,075 | 9,265 · 9,249 | 295 · 290 |
| Installed v15 | 312 | 354 | 371 | 8,713 · 8,713 | 126 · 126 |
| Direct control | 311 | 357 | 360 | 8,712 · 8,712 | 126 · 126 |
| Cursors | 325 | 382 | 472 | 8,890 · 8,889 | 202 · 202 |

Picking one of four builds adds compiler differences. Cursors chose
a fastest build on both CPUs for 164/301 inputs. Its choice stayed
within 25% on 275/301 inputs. At the level of complete submissions
it separated the passing peaks from the failing ones in 50/52
[split grids](SUBMISSIONS.md) and reproduced 29 exact passing sets.

Across 2,836 direct cases, all four estimates agreed exactly on 1,644
and within 1% on 2,776. Two control and two candidate runs per CPU
used 1,009.59 and 1,075.88 host CPU seconds (+6.57%). Cursors used
4.61× the native CPU time at the same launch count. The installed
worker supplied a separate 4,816 receipts.

## Replay locally

```sh
python3 -B -m experiments.locality.phase_summary --cursors --brief
python3 -B -m experiments.locality.trial_view --cursors cursors.html
python3 -B -m experiments.locality.trial_limits --queries
python3 -B -m experiments.locality.sapphire_pair --candidate cursors
```
