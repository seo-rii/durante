# Register copies after two conditional selections

This panel asks how much extra time a full-width integer copy costs when the
next iteration needs its result. It uses one static x86-64 ELF for all 16
inputs. Each four-byte input gives the zero-based index on each axis.

| Byte | 0 | 1 |
| --- | --- | --- |
| Width | 32 bits | 64 bits |
| Work | short | long |
| Copy operation | MOV | LEA |
| Next iteration reads | direct, RDX | copy, RAX |

The loop adds 17, then takes an unsigned minimum and maximum with two
consecutive CMP/CMOV pairs. The selected value stays in EDX or RDX. A
register MOV or a base-only LEA copies it into EAX or RAX. Both paths consume
the copy in a 64-bit running sum. On the direct path the selection feeds the
next increment immediately. On the copy path the increment reads the copy.

At fixed width, work and operation, only the first LEA's base register
changes. The two hot loops have identical machine code except for one ModR/M
byte. Both start on a 128-byte boundary and fit in 64 bytes through the back
edge. There is no memory access inside the loop.

## Reading the comparisons

- `mov` and `lea` compare direct to copy at each width and work setting.
  LEA gives a separate control for a dependency carried through arithmetic.
- `direct` and `copy` compare MOV to LEA with the same dependency path.
- `widths` compares 32 to 64 bits. Writing EAX or EDX clears the high half
  before the 64-bit checksum or next address calculation.
- `work` compares short to long. The long loop adds two immediate values to
  each of four independent counters on every iteration. This can expose
  throughput limits that obscure a latency difference in a busier loop.

A small direct-to-copy difference with MOV and a larger one with LEA would
be consistent with hiding the MOV latency on that processor. These timings
alone cannot identify a particular register renaming mechanism.

## Independent checks

Let `M = 2^width`. Start at M − 309, wrap the
increment modulo M, and clamp to [M − 309, M − 5]. Seventeen increments
fit. The eighteenth reaches M − 3, so the upper limit applies. The next
wraps to 12, so the lower limit applies and the 19-step cycle repeats.
The fixture sums complete cycles and the remainder for 8,388,608 iterations.
The six little-endian 64-bit output words are the last value, the sum
modulo 2⁶⁴ and the four independent counters.

The short loop executes nine instructions per iteration and the long loop
executes seventeen. Dispatch, one exit jump and output add 40 instructions.
The tests check the totals against the linked disassembly, verify the jump
table, compare each pair of loop bodies byte by byte and run all inputs
against an independent recurrence check.

Run `python3 -m unittest experiments.locality.test_copies` from the repository root.

## What happened

At either width the first Branches estimate was 13.93 ms for each
short loop and 13.90 ms for each long loop. The change removed the
control's dependence on whether MOV or LEA delivered the copy in the
short case (11.36 versus 13.90 ms). The medians of the last seven
native timings per core spanned 13.45–13.66 ms for all eight short
inputs. They rose to 14.875–15.720 ms for long ones. The estimate
misses that small cost of the extra work.
