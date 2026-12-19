# Time between a store and the next load of its value

The [static executable](stages.S) interleaves independent running
maxima. Each of 8,192 passes writes 512 words in order. All 16
inputs execute 4,194,304 updates. Three input bytes select
the distance D (0 through 3 for 1, 2, 4 or 8 updates), width W
(0 for four bytes, 1 for eight) and the load of the previous result
(0 first, 1 second).

## Array and oracle

Each pass starts at word 8 of a page-aligned array A. The first
eight words are zero seeds. The candidate values start at word 528,
leaving an eight-word gap after the results. For i from 0 through
511, compute the following unsigned maximum.

```text
S          = 2^(8W − 9) + 1
A[528 + i] = (i XOR 15) × S
A[8 + i]   = max(A[8 + i − D], A[528 + i])
```

A result written at i feeds update i + D in the same pass. For
D = 1 the very next update consumes it. For D = 8 seven independent
updates intervene. The final D results of a pass are never fed back.
The seeds and candidates remain unchanged across passes.

The candidates decrease within a block of 16 and every entry in
the next block exceeds all entries in the previous block. Since
D divides 16, the first candidate in each lane wins throughout
that block. The [fixture](stages.py) computes each result directly
as `(16 × floor(i / 16) + 15 − (i mod D)) × S`. The program emits
the final 512 words in little-endian order. Swapping the loads
must preserve all bytes. Changing D must change the output.

## Controls

Each width has a single aligned ten-instruction loop. Two indexed
loads feed an unsigned comparison and conditional move. The store
and both loads use the same array base with no displacement. Three
index increments, a bound check and a branch complete the loop. Only the
starting indices of the loads vary with D and load order. The width
comparison also changes the memory footprint and the output size.

The successful path executes 41,995,812 instructions, including
input, initialisation and output. The [tests](test_stages.py)
check the emitted loop, its bounds and the index exchange since
the final array cannot distinguish load order or pass count.

```text
36 + 7 × 512 + 8,192 × (6 + 10 × 512)
```

The 12 distance comparisons pair D = 1 with each larger distance
at fixed width and order. Eight width pairs and eight order pairs
change one coordinate each. The [schedule](assembly_clock.py)
balances widths and load orders within each distance.

```sh
python3 -B -m unittest experiments.locality.test_stages
python3 -B -m experiments.locality.stages
```

## What happened

The first Branches estimate stayed between 4.69 and 4.70 ms on
both CPUs. For four-byte words and the previous result read first,
the medians of the last seven native samples changed with distance.

| Distance | CPU 0, ms | CPU 2, ms | Estimate, ms |
| ---: | ---: | ---: | ---: |
| 1 | 4.46 | 4.71 | 4.69 |
| 2 | 6.79 | 6.53 | 4.69 |
| 4 | 5.41 | 5.40 | 4.69 |
| 8 | 4.03 | 3.63 | 4.69 |

A blanket extra charge for loading the previous store would also
hit distance one. Both cores were faster there than at distance two.
The [tree rule](TIERED.md) excludes adjacent writes. It cannot explain
the changes in this contiguous stream.
