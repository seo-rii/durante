# Shortest insertion and deletion script

Read two nonempty words A and B separated by whitespace. Each word has
at most 6,000 uppercase ASCII letters. An edit inserts one letter at any
position or deletes one existing letter. Print the fewest edits needed
to transform A into B, in decimal followed by a newline.

Changing one letter costs two edits. For example, `ABCD` becomes
`BCDA` by deleting the first A and appending it. This costs two,
even though all four positions differ.

## Solvers and independent check

The [C++](edits.cpp) and [Rust](edits.rs) submissions use 32-bit
entries for both algorithms. Let n and m be the word lengths and D
the minimum edit count.

* **Row** updates prefix costs in place. The empty-prefix boundaries
  cost i and j. Matching letters take the diagonal cost. Different
  letters cost one plus the smaller of the left and upper costs.
  Each run visits n × m cells and stores m + 1 entries.
* **Myers** advances a frontier of positions (x, y) reached after d
  edits. For diagonal k = x − y, a deletion advances x from k − 1
  and an insertion keeps x from k + 1. Choose the larger reachable
  x and extend through every following match. Adjacent diagonals
  belong to the preceding layer, so the updates can share a vector.
  The first layer to reach both ends gives D. Work is bounded by
  O((n + m)(D + 1)) and storage by O(n + m).

The [oracle](edits.py) uses Python integers as bitsets for the longest
common subsequence. Keeping L common letters saves L deletions and L
insertions, giving n + m − 2L. [Tests](test_edits.py) enumerate all
common subsequences of short binary words and check the native builds
on unequal lengths, repeated letters, disjoint alphabets, exact matches,
maximum length and invalid inputs.

## Fixed comparisons

For each length, keep A fixed and vary the edit distance. The first word
comes from the [common word generator](common.py) with seed
`0x5F3759DF`. Before each letter, multiply the unsigned 32-bit state
by 1,664,525 and add 1,013,904,223 modulo 2³². Multiply the new state
by 26 and use the high 32 bits as the offset from A.

For the near input, divide the first word into blocks of 128 and move
each block's first letter to its end. Include the partial final block.
This costs at most two edits per block. For the far input, generate
the second word from seed `0x9E3779B9`. The table lists exact
distances and the number of row cells per input.

| Letters per word | Near | Far | Row cells |
| ---: | ---: | ---: | ---: |
| 768 | 12 | 1,054 | 589,824 |
| 3,072 | 46 | 4,170 | 9,437,184 |
| 6,000 | 90 | 8,112 | 36,000,000 |

Four builds share the same six inputs. Compare the methods within each
compiler on all six inputs, near and far at each length, and adjacent
lengths within each build and input family. This gives 12 method pairs,
12 input-order pairs and 16 growth pairs. On each CPU, the balanced
schedule runs each executable and input eight times natively and twice
with each client. Use the same worker limits from 16 to 2,048 ms for
all four builds.

## First acquisition

[Recurrence](RECURRENCE.md) got all 12 method orders on the worker
when both CPUs separated the methods by a factor of at least 1.25.
Only six method ratios and seven individual durations agreed within
1.30× on both CPUs.

The input alone can change the preferred algorithm. At length 6,000
the GCC row method had direct CPU medians of 46.16 and 68.24 ms on
nearby strings. Myers needed only 0.67 and 0.89 ms. On distant strings
the row method took 47.22 and 68.10 ms, while Myers took 120.08 and
174.77 ms. The first metered reading on CPU 0 went from 1.32 to
125.98 ms for Myers and stayed close to 46 ms for rows. The fixed
launch cost still limits the accuracy of short measurements.
