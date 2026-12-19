# Independent integer work beside a register dependency

This panel measures how many independent additions fit beside one fixed
chain before throughput limits the loop. The `int_units` panel distributes
a fixed number of updates across chains. Here the main chain executes
4,194,304 times in every run and each step of the sweep adds work.

One static x86-64 ELF reads three zero-based indices. The first selects
0, 4, 8, 12, 16, 24 or 32 independent additions per iteration. The second
chooses the chain and the third chooses MOV or a base-only LEA to carry
the full 64-bit result from RDX to RAX for the next iteration.

| Chain | Five dependent operations before the copy | Update modulo 2⁶⁴ |
| --- | --- | --- |
| `add` | LEA +3, ADD 5, ADD 7, ADD 11, ADD 13 | x + 39 |
| `imul` | LEA +3, IMUL 5, ADD 7, IMUL 11, ADD 13 | 55x + 255 |

Both start at −143. The extra instructions add the integers 1 through
the selected count in order, cycling through R8 to R15. Each of these
eight counters starts at zero and receives at most four updates per
iteration. No extra addition reads the main chain or any other counter.
Each loop starts on a 256-byte boundary, has no memory access, and uses
a six-byte conditional branch at every size. With K extra additions, all
four forms execute 8 + K instructions in 31 + 4K bytes per iteration.

## Interpreting the sweep

- `add` and `imul` compare adjacent counts for each copy instruction.
  A flat region indicates that more work could overlap the existing
  dependency. Look for the point where sustained growth begins and check
  for any reversal when work is added.
- `span` compares zero with 32 additions for all four forms.
- `chains` and `copies` compare the two chains and the two copy
  instructions separately, with the independent work held constant.

The loop grows in bytes and in instructions. Its saturation point can
reflect instruction delivery or execution resources as well as arithmetic
latency. No particular processor width or timing threshold is assumed.

## Correctness

The output is ten little-endian 64-bit words. It contains the main result,
all eight independent counters and their combined sum including the main
result. The fixture calculates the multiply chain with a geometric sum,
while the tests compose the update repeatedly by doubling. The tests also
check the branch targets, register assignments, loop sizes and dynamic
instruction counts against the linked ELF. Dispatch, the final jump and
output cost 54 instructions in total.

Run `python3 -m unittest experiments.locality.test_issue` from the repository root.

## What happened

The counter totals matched the instruction formula on both passes
and both CPUs for each client. For MOV with the ADD chain, the first
Branches estimates at 0, 8, 16, 24 and 32 independent additions were
7.56, 7.58, 8.85, 11.41 and 13.96 ms on each CPU. The paired control
fell from 6.45 to 5.00 ms between 0 and 16, then reached 7.38 ms at
32. The medians of the seven later native runs at 0, 16 and 32 were
6.88, 9.08, 15.37 ms on one core and 6.815, 8.71, 13.96 on the other.

A residual error remains at the wide end of the sweep. With 32 adds
on the side, Branches gave 13.96 ms for either main chain, while the
native multiply case took 17.305 and 19.295 ms. The price floor models
demand for instruction issue without resolving all port conflicts.
