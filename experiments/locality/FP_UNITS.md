# Register dependencies in floating-point arithmetic

Can a CPU model distinguish division and square root from multiplication
at equal instruction counts? How does the difference change when four
independent chains can overlap?

The [Linux x86-64 control](fp_units.S) links one static ELF with 32
register-only loops. Supply four ASCII digits without a newline. The
[generator](fp_units.py) enumerates every combination.

| Digit | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Format | Scalar single (`ss`) | Scalar double (`sd`) | Four singles (`ps`) | Two doubles (`pd`) |
| Family | `div` | `sqrt` | | |
| Dependency | `serial` | `four` | | |
| Operation | `mul` | `special` | | |

Each iteration issues four updates. Each update applies one arithmetic
operation to an accumulator, then adds a bias to it. In `serial` all
four updates use XMM0. In `four` each of XMM0 through XMM3 receives
one update. Each loop starts on a 64-byte boundary. Within a format,
the arithmetic instructions and the loop branch have identical offsets.

| Family | `mul` operation | `special` operation |
| --- | --- | --- |
| `div` | Multiply by 10/16 | Divide by 13/8 |
| `sqrt` | Multiply by 9/16 | Take the square root |

## Reading the comparisons

Each comparison axis has 16 pairs. Within a fixed format and family,
compare `operations` for each dependency pattern, then compare
`dependencies` for each operation. A longer serial chain exposes more
of the cost of a dependent result. Independent chains can overlap until
another limit such as arithmetic throughput becomes significant.

The `widths` pairs select scalar or packed operation and `precision`
selects single or double. The `families` pairs also change the multiply
factor in the control. The packed single instructions have shorter
encodings. The timings include the additions, loop control and integer
checksum. These comparisons describe whole loops and cannot establish
the latency of an individual instruction.

## Checking the work

Register `r`, lane `j` starts at `(36 + 4*r + j) / 16` with zero-based
indices. The lane biases start at `(18, 19, 21, 23) / 16`. Each iteration
toggles a mantissa bit after all four updates, alternating the starting
bias with that bias plus 1/2. Every active accumulator stays in [2, 8)
and every arithmetic result before addition stays in [1, 5]. Inputs
and outputs remain finite and normal. The division and square root
paths avoid power-of-two operands. Inactive lanes keep their initial values.

The oracle computes both rounded operations in integer units of
2⁻²³ or 2⁻⁵². It rounds to nearest with ties to even, using a squared
midpoint test for square roots. The alternating bias makes the state
periodic. The oracle skips repeated pairs of iterations only after
verifying exact equality of the state at the same bias phase. An odd
iteration remains. Output consists of the four complete 16-byte
registers followed by the sum of the descending loop counters as a
little-endian 64-bit integer. This checksum records the full number
of trips even when the floating-point state repeats.

Each case executes 31 instructions for setup and dispatch, 1,048,577
iterations of 12 instructions, one jump and 15 instructions for output
and exit. The total is **12,582,971** including system calls.

The [tests](test_fp_units.py) check independent floating-point reference
values, rounding boundaries, input dispatch and every comparison. On
Linux x86-64 with GNU binutils they also assemble and execute all cases,
check malformed input and verify the instruction layout with objdump.

```sh
python3 -B -m unittest experiments.locality.test_fp_units
```

## Phase results

Each of the 32 cases has 16 native executions and eight metered
executions, split evenly between two CPUs, the control and Phase as
described in the [trial protocol](TRIALS.md). Every client execution
confirmed the instruction count and output. Phase estimates repeated
exactly. The two clients had the same aggregate outcomes.

Both native medians showed at least a 2× gap in all 16 comparisons
between multiplication and the special operation. Phase detected none.
Only one of the 16 estimated ratios was within 1.30× of both medians.
For a serial packed double square root, the reference times were about
31.65 and 31.56 ms. Its multiply control took 8.25 and 8.23 ms. Phase
estimated 10.89 ms for both. For dependencies at a fixed operation,
12 of 16 twofold gaps were detected. These inputs have since become
development controls.

```sh
python3 -B -m experiments.locality.fp_units_clock
python3 -B -m unittest experiments.locality.test_assembly_clock
```
