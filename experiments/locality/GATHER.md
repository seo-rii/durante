# Repeated table lookups under a conditional branch

[Scatter](SCATTER.md) isolates first writes. This [program](gather.S)
initializes the entire allocation, then scans a fixed list of 32,768
keys repeatedly. Each key selects a four-byte word that feeds a
comparison. Varying the address sequence separately from the branch
outcomes tests whether a meter can distinguish scattered reads from
the cost of an unpredictable decision.

## Four controls

Every case runs the same static x86-64 ELF. It consumes four ASCII
digits, each a zero-based position in the corresponding row below.
There is no trailing newline.

| Digit | Control | Values |
| --- | --- | --- |
| 1 | Target range in KiB | 128, 2,048, 16,384 |
| 2 | Scans | 16, 64 |
| 3 | Target order | ordered, shuffled |
| 4 | Branch outcomes | constant, mixed |

Every process clears the same 16 MiB table with 64-byte groups of
stores and writes all selected words before the scans. The keys
occupy a separate 128 KiB array. Scanning that array is always
sequential. The destination addresses differ as follows.

| Target range | Words per cell | Distinct 64-byte lines | Distinct 4 KiB regions |
| ---: | ---: | ---: | ---: |
| 128 KiB | 1 | 2,048 | 32 |
| 2 MiB | 16 | 32,768 | 512 |
| 16 MiB | 128 | 32,768 | 4,096 |

Each of the 32,768 equal-sized cells contains one selected word. A
multiplicative hash of the cell number supplies an offset within the
cell. Two odd multiplications and an invertible XOR shift permute
the cell numbers for shuffled scans. Both orders visit exactly the
same words once per scan. There are 16,468 decreases in the shuffled
sequence within a scan and none in the ordered sequence. Counts of
lines and regions describe the addresses alone. Neither physical page
sizes nor cache residency are assumed.

## Comparison and output

During setup, xorshift32 with seed `0xc001d00d` generates the word for
each key position. Moving a key moves its word as well. All six
layouts therefore supply the same sequence of comparison operands.
The loop loads a key into EAX, compares ECX with the indexed word
and branches if the word exceeds ECX in unsigned order. At
`0xffffffff` the branch never fires. At `0x7fffffff` it fires 16,319
times and changes outcome 16,365 times within each scan.

Each arm adds the key to its own sum, increments its own count and
jumps to the same loop tail. Every visit takes nine instructions,
including the loop test. A scan adds four more instructions for
entry and repetition. The fixed cost is 2,883,633 instructions,
including setup, output and exit. Totals are 7,602,289 and 21,758,257.
Whole-process time includes the table clear, key generation and
initial writes. The change from 16 to 64 scans shows the effect of
adding 48 scans to a fixed setup. A single run includes more than
the lookup loop.

The 32-byte little-endian answer contains the sum of each key times
its zero-based position, then the sums of the keys on the two arms
as unsigned 64-bit integers. Two unsigned 32-bit counts follow.
The first arm handles values at or below the threshold. The
[oracle](gather.py) partitions the keys by the high bit in a single
pass. The [tests](test_gather.py) construct and read the target
table independently, check the address sets and comparison sequences,
inspect the disassembly and verify all 24 answers.

## Replay

The registered pairs vary one control at a time. There are 16 adjacent
range pairs and 12 pairs each for scans, order and outcomes. The four
order and outcome combinations occupy the four positions of the
[assembly schedule](assembly_clock.py) for each range and scan count.
Each CPU runs each input eight times natively and twice per client.
The 576 process launches include 192 metered runs. These diagnostics
use the [child timer](TRIAL_CLOCK.md).

```sh
python3 -B -m unittest experiments.locality.test_gather
python3 -B -m experiments.locality.gather
```
