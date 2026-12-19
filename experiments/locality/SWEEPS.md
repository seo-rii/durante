# First writes and an independent computation

Does a store cost more when the destination is new to the process?
Does a computation after the last store change the measured difference?
The [assembly fixture](sweeps.S) uses one Linux x86-64 executable for
all 16 inputs. It writes eight passes over a 4 KiB aligned BSS area.
Each pass fills its buffer with the pass number in every 64-bit word.

The [generator](sweeps.py) uses a four-byte input. Each byte is 0 or 1.

| Byte | 0 | 1 |
| --- | --- | --- |
| 0 | 1 MiB per pass | 4 MiB per pass |
| 1 | One 8-byte scalar store per iteration | Eight 16-byte SSE2 stores per iteration |
| 2 | Return to the first buffer | Advance by one buffer |
| 3 | Finish immediately | Run a chain of 8,388,608 integer multiplications |

Only the step between passes changes in a layout comparison. Each pair
executes the same instructions, takes the same branches and stores the
same total number of bytes. The distinct memory written grows from 1 to
8 MiB or from 4 to 32 MiB. First writes, page allocation, cache reuse
and memory traffic can all contribute to the difference. Page size and
the host's huge-page policy can affect its magnitude.

The second comparison holds the layout fixed and appends a register-only
loop after all eight passes. Starting from 1 it multiplies by 1,664,525
modulo 2⁶⁴. It adds one setup instruction and three instructions per
iteration. Comparing the layout differences **in time units** with and
without this loop tests whether the memory charge survives unrelated
work. Even a perfectly additive clock gives a smaller ratio after the
same time is added to both sides.

## Checks

The 136-byte output contains the first and last word at each pass's
destination after all writes, followed by the final accumulator. Each
word is little-endian. Reused destinations read back sixteen eights.
Separate destinations read back the numbers 1 to 8 twice each.

The following counts include the read, output and exit system calls.
The extra loop adds 25,165,825 instructions to each row.

| MiB per pass | Bytes per iteration | Instructions without extra work |
| --- | --- | ---: |
| 1 | 8 | 4,194,489 |
| 1 | 128 | 721,073 |
| 4 | 8 | 16,777,401 |
| 4 | 128 | 2,883,761 |

Call `prepare(root)` in a private build directory. It returns a plan
and a dictionary of [benchmark cases](benchmark.py) keyed by labels
such as `1/128/disjoint/extra`. The plan binds the source, executable,
input and expected output digests. Its `layouts` pairs start with the
repeated buffer, and its `compute` pairs start with the shorter program.
The [tests](test_sweeps.py) check both pairings and all 16 oracles.

```sh
python3 -B -m unittest experiments.locality.test_sweeps
```

## Measured layout differences

The [registered trial](sweeps_clock.py) ran one executable on logical
CPUs 0 and 2 of an AMD EPYC 7B12 host. For each input on each CPU,
the [C launcher](../overhead_timer.c) measured eight native runs and
two runs of each diagnostic client (control and Balanced). The full
[archive](sweeps.json.gz) contains 384 launches. All 128 metered runs
matched the instruction counts above and had zero REP bytes and entries.

Each cell gives the time for separate buffers minus the time for one
reused buffer, in milliseconds. The native columns subtract per-input
medians of child user plus system CPU time. The Durante column subtracts
estimates from the frozen model. Both clients produced identical
estimates across repetitions and CPUs for every input.

| MiB per pass | Bytes per iteration | Multiplication loop | CPU 0 | CPU 2 | Durante |
| ---: | ---: | --- | ---: | ---: | ---: |
| 1 | 8 | Off | 4.7585 | 5.1590 | 1.2047 |
| 1 | 8 | On | 3.6680 | 5.2560 | 0.0000 |
| 1 | 128 | Off | 2.2555 | 4.8015 | 1.1534 |
| 1 | 128 | On | 2.3790 | 4.6755 | 0.1466 |
| 4 | 8 | Off | 14.4135 | 22.5385 | 3.2512 |
| 4 | 8 | On | 14.9520 | 22.8875 | 0.5244 |
| 4 | 128 | Off | 17.0595 | 22.3060 | 2.5407 |
| 4 | 128 | On | 15.8730 | 22.2760 | 0.6184 |

Separate buffers took longer in all 16 native comparisons. Adding the
same arithmetic to both layouts reduced the estimated gap by at least
75% in all four loop configurations. In the 1 MiB scalar case the
`load_delay_x4` counters for repeated and separate buffers fell from
7,089 and 27,015 to zero on both sides. Both estimates became exactly
8.207080 ms. This isolates a loss of separation in the two clients.
The differences across native CPUs also show why this run alone cannot
determine a fixed time per new page.

Replay the counters, verify the schedule and compare the gaps without
building the executable or timing the host again.

```sh
python3 -B -m experiments.locality.sweeps_clock
python3 -B -m unittest experiments.locality.test_sweeps_clock
```

## Keeping the cost of first writes

The [Phase replay](PHASE.md) reuses these native runs. The 1 MiB
scalar estimates with arithmetic became 8.636 and 9.840 ms.
The disjoint buffer is now more expensive in all eight pairs.
The 1.205 ms gap for this example remains much smaller than the
native gaps of 3.668 and 5.256 ms. None of the eight layout ratios
is within 1.30× of both native medians. For adding the arithmetic,
the number within that range fell from 5/8 to 2/8. Restoring the
write charge resolves a tie but leaves the price of touching a
large number of new pages uncertain.
