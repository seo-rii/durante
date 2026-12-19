# Conditional writes on a byte stream

The [scan experiment](SCAN.md) varies the order of selected integers.
This [static program](gates.S) follows a byte comparison with a store
on either one or both paths. Each visit executes three short blocks
before the loop repeats. The question is how much the order of branch
outcomes matters when the reads, writes, branch counts and lengths of
runs match.

## Workload

All 12 inputs run the same x86-64 executable. The first two bytes on
stdin select a size and a loop. The remaining N / 8 bytes hold flags
in increasing order from the least significant bit of each byte.
The [fixture](gates.py) sends the whole record together. It fits in
2,050 bytes even at the largest size. The executable unpacks the flags
once without branching on their values. It rereads them as individual
bytes for 4,194,304 visits in total.

| Size code | Bytes N | Complete passes P | Instructions |
| --- | --- | --- | --- |
| 0 | 256 | 16,384 | 27,348,939 |
| 1 | 2,048 | 2,048 | 27,305,259 |
| 2 | 16,384 | 256 | 27,520,299 |

In the periodic input a 32-byte pattern repeats. For each flag value
it has four runs of length 1, two of length 2, one of length 3 and
one of length 5. To make the shuffled input, independently permute
the zero-run and one-run lengths over the full array, then alternate
the runs again. Both inputs begin with zero and end with one.
Each has N / 2 ones and N / 2 − 1 changes inside a pass. Including
boundaries between passes gives exactly 2,097,151 changes in the
data-dependent branch across the entire run. A short shuffled array
still repeats many times and a CPU may learn that pattern.

## Stores and answers

* Loop 0 (`map`) stores the current flag to its corresponding output
  index. It writes 4,194,304 bytes in total.
* Loop 1 (`filter`) stores only ones and advances an output pointer
  for each of them. It writes 2,097,152 bytes in total. The second
  half of the output remains zero.

The input and output are disjoint. Output starts 64 bytes past a
page boundary. Each pass starts writing at the same address. Within
a loop the two layouts produce the same sequence of read addresses
and the same sequence of write addresses. For `filter` the spacing
of writes among reads changes with the flags.

After the last pass the executable scans all N output bytes. It emits
two little-endian 32-bit integers, the sum and the number of changes
from an initial zero. Both layouts yield (N / 2, N / 2 − 1) for `map`
and (N / 2, 2) for `filter`. The [tests](test_gates.py) also check
unbalanced patterns and inspect the machine code, since the answer
alone cannot distinguish the input orders or count the passes.

## Instruction count and comparisons

For `map` the zero and one paths take seven and six instructions per
visit. For `filter` the counts are six and seven. The following count
covers both loops on the balanced inputs.

```text
43 + 5 × (N / 8) + 7N + 5P + 13 × (4,194,304 / 2) + 8N
```

The fixed part includes input, dispatch, the jump to the final scan,
scan setup and output. Unpacking takes five instructions per packed
byte plus seven per flag. Each pass adds five instructions outside
the visits. The final scan takes eight instructions per output byte.

The six periodic versus shuffled pairs isolate input order within
each size and loop. The six loop pairs also change store count,
address generation and branch locations. The eight adjacent-size
pairs vary repetition, working set and setup cost together. Timing
alone cannot identify a branch miss rate. The [schedule](assembly_clock.py)
balances all four treatments of each size on each CPU.

```sh
python3 -B -m unittest experiments.locality.test_gates
python3 -B -m experiments.locality.gates
```

## What happened

At 16,384 bytes the periodic map took 3.72 and 3.62 ms in the
medians of the last seven native timings. The first paired control
estimated 8.40 ms on both cores. Branches reduced this to 4.39 ms.
The shuffled map took 8.12 and 7.76 ms and both meters gave 11.76 ms.

The small shuffled filter illustrates the limit of the short history.
At 256 bytes the native medians were 3.64 and 3.48 ms. The first
estimate remained at 9.66 ms. Replaying the same shuffled array
16,384 times did not buy it the discount given to the shorter motif.
