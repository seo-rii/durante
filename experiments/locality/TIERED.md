# Reading a new parent on the next tree level

The [staged scans](STAGES.md) move through contiguous input.
This [static executable](tiered.S) repeatedly halves a tree index.
It separates two questions about a short loop. How does the time
change when the next iteration reads the value just stored? How does
a bounds check before the loads change that comparison?

## Workload

Three bytes on stdin select size, destination and bounds check.
The tree occupies N 64-bit words. Initialise word i to N − i.
The root is at index 1 and index 0 is unused. For each pass, start
at parents N/4, N/4 + 2, …, N/2 − 2. At parent i, load the two words
at 2i and 2i + 1, select their unsigned minimum with a conditional
move, store it and shift i one bit to the right. Stop after writing
the root. The next path starts without resetting the tree.

| Size byte | Words N | Levels H | Paths per pass K | Passes P | Total parent updates | Instructions |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 512 | 8 | 64 | 4,864 | 2,490,368 | 29,278,547 |
| 1 | 32,768 | 14 | 4,096 | 43 | 2,465,792 | 28,311,794 |
| 2 | 1,048,576 | 19 | 131,072 | 1 | 2,490,368 | 32,374,925 |

For destination 0 (`linked`), store at i in the same tree. Each step
except the last produces one of the next step's two operands. For
destination 1 (`split`), store at N + 8 + i. The extra eight words
shift the output by one cache line relative to a page boundary.
Changing the destination changes a register before dispatch. The
instruction addresses, load addresses and sequence of parent indices
stay fixed. The split case also changes the footprint, the values
selected and the cost of first touching output pages.

For check 1 (`checked`), an unsigned comparison branches to failure
if i ≥ N/2. Every path has 1 ≤ i < N/2, so both children are in range
and this branch is never taken. Check 0 (`plain`) leaves the comparison
in place and replaces the branch with a register-only `test`. The two
loops begin at 64-byte boundaries. Both execute 11 instructions per
level, including the two instructions before the address calculations.
The [fixture](tiered.py) counts every executed instruction, including
initialisation and output.

```text
43 + 4N + P × (3 + K × (6 + 11H)) + 5H
```

## Independent answers

The first output word is the sum of the root results from all paths.
The remaining H words are the final values on the left edge, starting
at N/4 and ending at 1. All words are little-endian unsigned 64-bit
integers. Number the edge positions k from 0 at the bottom.

For `linked`, each newly visited pair in the first pass sets a smaller
minimum, starting at N/2 − 1 and decreasing by four to 3. Later passes
keep 3 at the root. Along the left edge the minimum comes from the
last visited leaf pair in that subtree. The first two levels share
the same pair because the traversal skips every other bottom parent.

```text
root sum = K × (N/4 + 1) + (P − 1) × K × 3
edge[k]  = N/2 − max(4, 2^(k+1)) + 3
```

For `split`, each parent always selects its original right child.

```text
root sum = P × K × (N − 3)
edge[k]  = N − N/2^(k+1) − 1
```

The [tests](test_tiered.py) reduce explicit arrays from leaf indices,
compare the formulas with the executable and inspect the assembled
load, store and branch instructions. The [schedule](assembly_clock.py)
balances the four treatments within each size. Six destination pairs
and six bounds-check pairs hold size fixed. The eight adjacent-size
pairs also vary depth, pass count and the initial fill.

```sh
python3 -B -m unittest experiments.locality.test_tiered
python3 -B -m experiments.locality.tiered
```

## What happened

With 32,768 entries and a bounds check, the medians of the last
seven native readings for linked buffers were 5.54 and 5.43 ms.
Separate output took 3.59 and 2.24 ms. The paired control charged
3.28 ms either way. On both cores Branches gave 5.35 ms for the
linked buffers and retained 3.28 ms for separate output.

All six matched buffer comparisons put the linked case behind on
both CPUs. The new counter reproduced those six orders. It only
partly reproduces the change of scale. At 1,048,576 entries the
checked linked loop took 8.647 and 7.175 ms, with an estimate of
5.47 ms. These controls helped develop the meter.
