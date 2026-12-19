# A change of working set midway through a walk

How soon does a serial pointer walk reflect a change in the number of
active records? The [program](seasons.S) runs the same four-instruction
loop twice in one process. The first traversal can influence the cache
and sampled history seen by the second. The result reports both halves
individually. The duration covers the whole process, including setup.

## Workload

One 16 MiB table has 262,144 lines at 64-byte intervals. Each line
holds two records with a 32-bit next index and a 32-bit payload. The
first slot cycles through a subset of K lines and the second visits
every line. Both share the same table base. K takes the values 512,
2,048, 8,192, 32,768, 65,536 and 131,072.

Read exactly three bytes. The first is the zero-based index of K in
the list above. The next two choose a slot for each traversal, 0 for
the subset or 1 for the full table. Each traversal starts at logical
ordinal zero. Each of its 543,037 steps adds the current payload to
a 32-bit sum and uses the loaded link as the next index. Write the
final index and sum for the first traversal, then the same pair for
the second. The four words are little-endian.

For a ring with M lines, either K or 262,144, logical ordinal x
supplies payload x + 1. Use these mappings.

```text
next(x) = (1664525 × x + 1013904223) mod M
line(x) = (227769 × x) mod 262144
index(x, slot) = 8 × line(x) + slot
```

The increment is odd and the multiplier equals one modulo four.
This gives a full period for each power-of-two M. Multiplication
by 227,769 also permutes the full table. During initialization the
program visits physical lines in ascending order, recovering the
logical ordinal by adding 48,265, the modular inverse of 227,769.
It writes both links in every line, including unreachable subset
slots. Every input initializes the same memory addresses.

The [oracle](seasons.py) adds M(M + 1)/2 for every complete turn
and follows only the partial turn. The [tests](test_seasons.py)
independently build physical links, check a complete cycle and
accumulate all visited payloads. The disassembly check counts
9,325,076 instructions on each successful input.

## Comparisons

All 24 inputs use one static ELF. The 12 opening and 12 ending
comparisons vary one traversal while keeping the other fixed.
Six order comparisons exchange the traversals, holding their combined
work and set of visited lines fixed. The 20 adjacent-size comparisons
include five controls in which neither traversal selects the subset.
Those five change K while preserving every visited record. A change
in total duration can include effects of overlap and warm caches, so
it cannot by itself identify a latency for an individual load.

The shared [schedule](assembly_clock.py) interleaves the four choices
at each K. Each CPU runs each input eight times natively and twice
with each client, for 576 launches in all.

```sh
python3 -B -m unittest experiments.locality.test_seasons
python3 -B -m experiments.locality.seasons
```

## First acquisition

With 512 active lines in both halves, [Recurrence](RECURRENCE.md)
gave 14.98 ms on CPU 0 against native medians of 8.15 and 8.09 ms.
Using the entire table in the second half raised the prediction to
38.83 ms and the medians to 42.82 and 49.08 ms. Starting with the
full table instead gave 60.36 ms against 37.41 and 54.86 ms.
History from the previous phase can affect the estimate even when
both halves together contain the same work.

At 65,536 active lines in both halves the estimate was 83.36 ms
against 32.07 and 34.07 ms. The sampler distinguishes very small
subsets from a full traversal more reliably than intermediate sets.
These timings include initialization and output.
