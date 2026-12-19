# Conditional updates in a rolling LCS row

When two solvers evaluate the same number of cells, how much does
branch predictability matter? The [assembly control](ribbons.S)
uses the recurrence from [Common](COMMON.md). One static x86-64
binary runs both updates on the same two byte strings. The number
of retired instructions depends only on the string length.

## Four match patterns

For each length n, compare every byte of A with every byte of B.
The fraction of equal cells is exact. Each shuffled word has the
same number of copies of every byte in its alphabet.

| Rate | Pattern | A and B | Equal cells |
| --- | --- | --- | ---: |
| low | regular | All zero against all one | 0 |
| low | random | Independent permutations of repeated bytes 0 through 7 | 1/8 |
| half | regular | Alternating 0 and 1 with opposite starting bytes | 1/2 |
| half | random | Independent permutations of repeated bytes 0 and 1 | 1/2 |

The two half-rate inputs hold the byte counts and total number of
matches fixed. Their order changes the pattern of equality decisions.
The low-rate pair changes both frequency and order. A comparison of
the two updates on a single input also changes the dependency through
the left cell. It measures the combined effect of those instructions
and their branches.

The [fixture generator](ribbons.py) starts each shuffled word with
byte `i mod alphabet_size` at offset i. It uses a descending
Fisher–Yates shuffle with 32-bit xorshift steps of 13 left, 17 right
and 5 left. The seeds are `0x9e3779b9` for A and `0x243f6a88` for B.
At offset i, advance once and swap with offset `x mod (i + 1)`.

## Output and work

A single input packet contains the update byte (0 for branch or 1 for
select), n as a little-endian 16-bit integer and the n bytes of each
word, A first. The executable accepts lengths 1 through 1,536. Its
largest valid packet is 3,075 bytes. The harness supplies the whole
packet in one write.

For every prefix of A, the last column holds the length of its longest
common subsequence with B. The two little-endian 32-bit outputs are
the final length and the sum of these lengths over all nonempty
prefixes of A. The [tests](test_ribbons.py) check the bitset oracle
against a scalar recurrence on short binary strings, run the executable
on all registered inputs and verify the compiled dispatch table.

Each cell loads the value above and increments the saved diagonal.
Both paths then spend four instructions choosing the new value.

* Branch compares bytes and jumps on mismatch. A match copies the
  incremented diagonal and jumps to the store. A mismatch uses a
  comparison and a conditional move to take the larger of left and up.
* Select computes that maximum at every cell. A byte comparison and
  a conditional move replace it with the incremented diagonal on a match.

The store, diagonal update and loop control take another five
instructions per cell. Entry costs 25 instructions. Each row adds
eight outside the cell loop, and the final jump and output add 13.
The total is `38 + 8n + 11n²`.

| Length | Cells | Instructions per run |
| ---: | ---: | ---: |
| 256 | 65,536 | 722,982 |
| 768 | 589,824 | 6,494,246 |
| 1,536 | 2,359,296 | 25,964,582 |

## Replay

The [registration](ribbons-inputs.json.gz) contains 24 inputs.
There are 12 paired comparisons each for updates, patterns and rates,
plus 16 comparisons of adjacent lengths. For each length and rate the
[four-treatment schedule](assembly_clock.py) balances the two patterns
and both updates. The two CPUs run in reverse orders, with eight
native and two runs per client per input on each CPU. That gives 576
launches including 192 metered runs. Timings include input and output.

```sh
python3 -B -m unittest experiments.locality.test_ribbons
python3 -B -m experiments.locality.ribbons
```

## First acquisition

At length 1,536 with random balanced updates, the branch took
3.19 and 4.43 ms on the two CPUs, compared with 2.59 and 3.07 ms
for selection. [Resident](RESIDENT.md) estimated 4.84 and 3.57 ms.
With rare periodic updates, the branch took 2.13 and 3.69 ms and
selection 2.53 and 3.06 ms. The CPUs disagreed on the winner, so
the predicted 2.97 and 3.57 ms cannot be treated as an unambiguous
ranking success. Both tests keep initialization and output.
