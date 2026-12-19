# Independent walks on the same ring

[Gather](GATHER.md) reads indices from a sequential array. Here every
load gets its address from a previous load in the same lane. One lane
forms a serial chain. With several lanes the processor can start a
load in one lane while another waits for data. The test asks whether
the measured speedup changes with the number of independent chains
when every width reads the same words equally often.

## Inputs and addresses

One static [x86-64 program](chases.S) accepts three ASCII digits
without a trailing newline. Each digit selects a zero-based position
in one row.

| Digit | Control | Values |
| --- | --- | --- |
| 1 | Ring extent in KiB | 32, 256, 2,048, 16,384 |
| 2 | Total loads in the walks | 262,144 or 786,432 |
| 3 | Active lanes × loads per lane in one iteration | 1×8, 2×4, 4×2, 8×1 |

The table starts on a 4 KiB boundary. Each 64-byte line in the chosen
extent holds a 32-bit byte offset at its start. For a ring of `N`
lines, compute `u = (i * 0x4453) mod N` and
`P(i) = ((u XOR (u >> 5)) * 0x345b) mod N`. Both multipliers are
odd, the XOR shift is invertible and the sizes are powers of two.
Consequently `P` permutes the lines. Line `P(i)` points to line
`P((i + 1) mod N)`, so every start reaches the entire ring.

| KiB | Lines | 4 KiB regions | Complete sweeps, short / long | Instructions, short / long |
| ---: | ---: | ---: | ---: | ---: |
| 32 | 512 | 8 | 512 / 1,536 | 597,583 / 1,777,231 |
| 256 | 4,096 | 64 | 64 / 192 | 651,343 / 1,830,991 |
| 2,048 | 32,768 | 512 | 8 / 24 | 1,081,423 / 2,261,071 |
| 16,384 | 262,144 | 4,096 | 1 / 3 | 4,522,063 / 5,701,711 |

A sweep is `N` loads across all lanes. The eight starting positions
in ring order are 0, 4, 2, 6, 1, 5, 3 and 7 eighths of a turn. The
first `W` positions are evenly spaced for each tested width `W`. Each
lane advances `N / W` steps per sweep. These arcs cover the ring once,
and the active pointers end at a permutation of their starting
positions. Changing the width preserves the table bytes, the number
of visits to each address and the total work counted in instructions.
The order of accesses across lanes changes.

## Exact work and answer

Each 128-byte-aligned loop visits its lanes in round-robin order.
Every load replaces its own address register. The following addition
contributes that offset to one of four 64-bit sums. All widths execute
eight such pairs, a decrement and a conditional branch per iteration.
The check for the last iteration lies within the first 64 bytes.
For `V` visits the entire successful run takes
`79 + 15 * N + 18 * (V / 8)` instructions.

The 16-byte answer contains two little-endian 64-bit integers. The
sum of all loaded offsets is `32 * V * (N - 1)`. The sum of the final
eight pointers, including inactive ones, equals the sum of the eight
starting offsets. Both are independent of the width. The
[oracle](chases.py) computes them directly. The [tests](test_chases.py)
build an explicit successor table, walk every width, check address
coverage and run all 32 inputs. Since the answers agree across widths,
the tests also inspect the dispatch table, starting registers and
load dependencies in the executable.

Whole-process timing includes the initial writes and any page faults.
At a fixed extent the longer input adds 524,288 loads with the same
setup. For a width comparison use the same extent and visit count.
A change of extent also changes setup work, cache access and potential
translation costs. The layout does not assume a particular cache size
or physical page size.

## Replay

The [balanced schedule](assembly_clock.py) puts the four widths in the
four treatment positions for each extent and visit count. Each CPU
runs each case eight times natively and twice per client using the
[child timer](TRIAL_CLOCK.md). Across both CPUs this gives 768
launches, including 256 metered runs. There are 24 adjacent extent
pairs, 16 short-to-long pairs, 24 adjacent width pairs and 8 direct
one-to-eight-lane comparisons.

```sh
python3 -B -m unittest experiments.locality.test_chases
python3 -B -m experiments.locality.chases
```

## Overlap on the registered ring

All eight one-lane versus eight-lane comparisons in the
[direct capture](chases.json.gz) favored eight lanes. On both CPUs
every eight-lane timing beat every serial timing for the same input.
The native median speedup reached 2× in all eight comparisons.
Overlap got the direction right eight times, but predicted at least
2× on both CPUs only three times. Two of the eight predicted speedups
were within a factor of 1.30 of the native speedup on both CPUs.

The table shows 786,432 loads. Native times are medians of all eight
runs on CPU 0 / CPU 2, in milliseconds. The first Overlap estimate
was identical on the two CPUs. A second direct capture checked
sensitivity to native variation and is excluded from the scores.

| Ring | Lanes | Native ms | Overlap ms | Native ms in second capture |
| --- | ---: | ---: | ---: | ---: |
| 2 MiB | 1 | 14.25 / 14.42 | 15.48 | 14.22 / 15.20 |
| 2 MiB | 2 | 7.90 / 8.03 | 5.37 | 8.05 / 8.64 |
| 2 MiB | 4 | 4.93 / 4.99 | 5.03 | 4.79 / 5.54 |
| 2 MiB | 8 | 3.69 / 3.85 | 4.66 | 3.52 / 4.06 |
| 16 MiB | 1 | 77.62 / 88.98 | 10.81 | 93.17 / 83.19 |
| 16 MiB | 2 | 29.05 / 42.21 | 6.05 | 37.48 / 27.24 |
| 16 MiB | 4 | 10.59 / 12.46 | 5.78 | 13.98 / 15.91 |
| 16 MiB | 8 | 7.26 / 11.14 | 5.45 | 9.58 / 11.41 |

Increasing the ring from 2 to 16 MiB made the serial walk slower
on both CPUs, yet Overlap predicted a shorter run at both load counts.
At 786,432 loads, the serial samples recorded 433 and 431 far hops,
respectively, while `load_delay_x4` fell from 189,288 to 24,019.
All three parallel widths in the table recorded zero in that counter.
The two serial inversions persisted in the second capture. All 128
Overlap estimates matched their counterparts exactly across captures.

## Replay with dependent depth

[Depth](DEPTH.md) restored the increasing serial cost from 2 to
16 MiB at both load counts. On each CPU, both readings became
cheaper as the number of independent chains grew from one to
two, four and eight at each of those two sizes. With 786,432
loads at 16 MiB the first estimates were 47.93, 26.32, 17.20
and 10.71 ms. The serial estimate still fell well below both
native medians. The [full-pointer experiment](SPOKES.md) also
exposes how much the per-block cap affects short loops.
