# Scattered writes across a fixed virtual range

[Touches](TOUCHES.md) measures dense and sparse first writes. This
[control](scatter.S) asks whether revisiting a small number of widely
separated pages can look as expensive as writing almost the whole
64 MiB table. All 24 cases run the same static x86-64 executable.
Each process starts with a page-aligned zero-initialized BSS array of
16,777,216 four-byte words. There is no loop clearing the table.

## Addresses

Each visit advances a 32-bit xorshift generator seeded with
`0x6d2b79f5`. The shifts are left 13, right 17 and left 5, in that
order. For a selected count P, the top log₂(P) bits choose a slot in
a grid of P equally spaced pages. Bits 8–17 choose one of 1,024 words
on the selected page. Changing P changes only an input mask. Even at
the smallest P, the selected pages span at least 60 MiB.

| Selectable pages | Stride in 4 KiB pages | Distinct at 65,536 visits | Distinct at 262,144 visits |
| ---: | ---: | ---: | ---: |
| 16 | 1,024 | 16 | 16 |
| 64 | 256 | 64 | 64 |
| 128 | 128 | 128 | 128 |
| 512 | 32 | 512 | 512 |
| 2,048 | 8 | 2,048 | 2,048 |
| 16,384 | 1 | 16,069 | 16,384 |

These are exact counts of 4 KiB regions in the array. Physical
allocation, page faults and transparent huge pages depend on the OS.
A large gap between sampled addresses alone is weak evidence for a
large allocation.

## Paired loops

The executable reads three ASCII digits in one request. Each digit
is a zero-based index into the registered page counts, visit counts
and address forms respectively. Each loop computes both the index
and the effective pointer with LEA. The indexed form clears the
pointer and uses `(%r8,%r10,4)` for the load and store. The pointer
form clears the index and uses `(%r13)`. In each loop the surviving
address representation is still available at the next entry.
Both loops sum the old values, increment the word, and store it back.
Each loop starts at a 64-byte boundary and executes 21 instructions
per visit. The entire run takes 43 + 21 × visits instructions.

The two forms must emit the same 24 bytes. The output contains the
final generator state and final word value as little-endian unsigned
32-bit integers, then the sum of word indices and sum of old values as
unsigned 64-bit integers. For a word visited c times, the old values
sum to c(c−1)/2. The [oracle](scatter.py) uses this identity and
computes each page by multiplication. The [tests](test_scatter.py)
simulate the updates in order using a bit mask, verify the observed
page counts and inspect the disassembled loops.

## First measurements

At 262,144 visits the native medians grew with the number of
pages for both forms. Traffic charged most of the 64 MiB span for
the indexed form even at 16 pages. It missed that cost entirely
when the address survived in a pointer. The four estimates per case
were identical on all 24 cases.

| Pages | Indexed native | Pointer native | Indexed Traffic | Pointer Traffic |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 1.15 · 1.26 | 1.15 · 1.27 | 46.32 | 1.74 |
| 128 | 2.44 · 2.68 | 2.32 · 2.68 | 48.92 | 1.74 |
| 2,048 | 9.03 · 12.07 | 9.24 · 11.77 | 49.17 | 1.74 |
| 16,384 | 57.34 · 71.08 | 58.82 · 71.26 | 49.19 | 1.74 |

All times are milliseconds. Native values are medians of the last
seven runs on CPUs 0 and 2 respectively. The two forms separate
address recognition from estimating the number of distinct pages.
See the [three complete problems](TRANSFERS.md) for worker results.

## Reproduction

The plan registers 20 adjacent page-count comparisons, 12 visit-count
comparisons and 12 comparisons of address forms. The latter use the
same locations in the same order. For each page count, the two visit
counts crossed with the two address forms supply the four positions
in the balanced schedule. With the [isolated timer](TRIAL_CLOCK.md),
each of two CPUs runs eight native trials and two trials per meter
per case, for 576 launches in total. The original paired clients are
the control and [Traffic](TRAFFIC.md).

Run the following from the Durante root with GNU binutils on Linux
x86-64. Registration only checks the output bytes and build identity.
The measurement archive is separate.

```sh
python3 -B -m unittest experiments.locality.test_scatter
python3 -B -m experiments.locality.scatter --register new-scatter-inputs.json.gz
python3 -B -m experiments.locality.scatter
```
