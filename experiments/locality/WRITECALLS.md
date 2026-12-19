# Reporting a light's state one byte or one block at a time

The two programs solve the same prefix parity problem. Can a single
CPU estimate recover the cost of sending the answer through many
small writes, across both compilers and all input lengths?

## Problem and programs

A light starts off. Read one line of 1 through 49,151 ASCII commands,
followed by LF and EOF. A zero keeps the current state and a one
toggles it. Print the state after each command, using zero for off
and one for on. End the line with LF. For example, `110101` produces
`100110`.

Build [writecalls.cpp](writecalls.cpp) as static C++20 with GCC and
Clang at `-O2`. Both methods first read and validate the whole line
and compute the running parity in place. **Byte** sends one byte per
`write` to standard output. **Buffer** sends up to 4,096 bytes. Both
advance by the number of bytes actually written, retry interruptions
and fail on a zero-length write or any other error.

## Inputs and checks

The [generator](writecalls.py) chooses the correct state trace first,
drawing one bit at a time from Python's `Random` with seed
`0x235b3f57`. A command is one exactly when two successive states
differ, including the initial off state. Longer traces extend shorter
ones. Each case label counts bytes in one stream **including** LF.

| Bytes each way | Commands | Byte writes | Block writes |
| ---: | ---: | ---: | ---: |
| 4,096 | 4,095 | 4,096 | 1 |
| 16,384 | 16,383 | 16,384 | 4 |
| 49,152 | 49,151 | 49,152 | 12 |

The table assumes each write succeeds in full. Pipe readers may
consume different amounts per read. The [direct runner](../overhead.py)
allows 64 KiB of stdout. Worker requests need output and capture
limits at least as large as the complete answer, including LF.
Keep the worker and direct CPU times separate because the consumer
and pipe scheduling may change the cost.

The [tests](test_writecalls.py) recover the state from cumulative
toggle counts and verify both registered digests. All four builds
handle line endings before, at and after a block boundary and reject
malformed input without writing. A test-only wrapper checks request
lengths, interrupts two writes, forces partial progress and tests
zero and error returns.

## Schedule

The [schedule](walk_measure.py) pairs four executables with three
inputs on both CPUs using the child timer. Each pair has eight native
runs and two runs per client on each CPU, giving 192 native and 96
metered runs. Compare the two methods within a compiler at each size
for six pairs, and adjacent sizes within a build for eight pairs.

## First measurements

[Traffic](TRANSFERS.md) selected buffered output on all six clear
method comparisons under both native protocols. Here are the largest
GCC cases in milliseconds. The native columns show later direct
medians and later worker means. The last column shows the first
Traffic estimates. Values are in CPU 0 and CPU 2 order.

| Method | Direct | Worker | Traffic |
| --- | ---: | ---: | ---: |
| Byte | 40.33 · 42.32 | 54.53 · 62.96 | 42.15 · 42.15 |
| Buffer | 0.53 · 0.63 | 1.41 · 1.51 | 1.24 · 1.24 |

The much shorter buffered runs change the apparent speedup.
Traffic captured zero of six method ratios within a factor of 1.30
on both direct schedules and five of six against the worker. At
the eight worker limits it recovered all 92 unanimous decisions
and all 18 cases where only one method finished, on each CPU.
