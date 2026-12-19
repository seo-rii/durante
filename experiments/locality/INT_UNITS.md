# Equal instruction counts and different integer work

One [static x86-64 executable](int_units.S) performs 3,145,740,
6,291,516 or 25,165,956 register updates. A four-byte input chooses
the update count, operation, unroll and number of independent
chains. Check all four output registers and the update count. The
[tests](test_int_units.py) verify the binary's loop alignment,
destinations and encoded lengths. The [oracle](int_units.py) uses
closed forms and arithmetic modulo 2⁶⁴.

For an unroll of U, each iteration has 4U updates and three loop
instructions. The 23-instruction dispatcher, one jump and 15-instruction
finish give a total of 39 + N + 3N/(4U). Each update occupies four
bytes. Compare four writes to one register with one write to each
of four. The add and rotate pair keeps the length and destinations
fixed. LEA and IMUL implement the same multiplication by five.
Unrolling changes the loop overhead at a fixed number of updates.

## What the fixed client could see

For the 48 cases, both CPUs each contributed eight uninstrumented
runs, two control and two [Feedback](FEEDBACK.md) measurements.
All 1,152 launches passed the output check. We also checked the exact
instruction count in each instrumented report. The first observations
are judged against the median of the seven later native runs on each
core. Both reference cores must agree with a gap of at least 1.25×.
Ratio accuracy uses every pair and a factor of 1.30 on each CPU.

| Contrast | Clear / total | First CPU order | Feedback order | Feedback ratio |
| --- | ---: | ---: | ---: | ---: |
| One chain vs four | 22/24 | 22 | 22 | 9/24 |
| LEA vs IMUL | 12/12 | 12 | 12 | 5/12 |
| ADD vs ROL | 3/12 | 1 | 0 | 6/12 |
| One vs three groups | 0/24 | — | — | 24/24 |
| Adjacent update counts | 32/32 | 32 | 32 | 9/32 |

The control and Feedback each gave four identical estimates on
every input. For both, 25/48 times were within 1.30× of the later
direct medians on both CPUs. Stability alone could not separate
the add and rotate bodies. All twelve comparisons tied in the model.

For example, with 25,165,956 updates, four chains and three groups
per trip, native ADD took 3.29 and 3.88 ms on the two CPUs. ROL took
5.11 and 4.76 ms. Both estimates were 2.44 ms. These are illustrative
readings. Only the comparisons meeting the threshold on both cores
enter the clear-order count.

## A limit on throughput

The [next client](ROTATION.md) compares the implied issue time for
two scalar rotates per cycle with the existing duration of a
register-only self-loop. If the loop already has a longer path it
pays no extra cost. In quarter cycles, with R rotates, N instructions
and E units of existing excess, the new excess is max(E, 2R − N).
It uses the extended encoding before truncation. The short and long
loops use the same rule. The original prices are unchanged.

The new client was developed after seeing these results. Its
repeat measurements on this suite check regression and the intended
effect. They do not constitute an independent transfer test.

```sh
python3 -B -m unittest experiments.locality.test_int_units
python3 -B -m experiments.locality.int_units > integer.json
python3 -B -m experiments.locality.phase_replay --rotation > repeated.json
```

On the repeat, the same 384 meter launches with the original 768
native readings gave all three clear rotate orders. The ratio score
rose from 6 to 7 of 12, while the unroll score fell from 24 to 23
of 24. For the four independent ROL chains above the estimate rose
to 3.85 ms. ADD stayed at 2.44 ms and serial ROL stayed at 7.64 ms.
The 22 clear dependency choices, 12 multiplier choices and 32 size
choices stayed correct. The number of accurate absolute times
remained 25 of 48.
