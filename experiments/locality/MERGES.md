# Merging sorted event streams

A log service has K event sources, each with the same number of entries.
Read them in timestamp order and return two checksums of the merge.
Changing which stream supplies the next event affects the sequence of
comparisons even when all the timestamps stay the same.

## Input and output

Read three unsigned decimal integers `K N O`. K is a power of two from
1 through 65,536. N is a multiple of K between K and 262,144 inclusive.
O is either 0 or 1. Each stream has L = N / K events.

Use zero-based stream numbers i and offsets j. Each event has a unique
timestamp from 0 through N − 1.

* For O = 0 (blocked), the timestamp is iL + j. Finish one stream
  before moving on to the next.
* For O = 1 (striped), the timestamp is jK + i. Visit each stream
  once before returning to the first.

After merging in increasing timestamp order, let r be the one-based
position of an event. Print the sum of r(i + 1) and the sum of r(j + 1)
on one line separated by a space. Each sum fits in 64 bits since it is
at most N²(N + 1)/2.

For example, `2 6 1` selects streams 1, 2, 1, 2, 1, 2 with one-based
offsets 1, 1, 2, 2, 3, 3. The output is `33 50`.

## Implementations

The [C++](merges.cpp) and [Rust](merges.rs) programs each keep one
pending event per active stream. The timestamp occupies the high half
of a 64-bit key and the stream number occupies the low half.

* The binary heap pops the first event and pushes the next from that
  stream until it runs out. Its size falls as streams finish.
* The tournament tree stores a stream at each leaf. A replacement
  updates the minima on its path to the root. An exhausted leaf gets
  the largest unsigned 64-bit value. Each update still traverses the
  tree's entire height.

Both methods need O(K) space and O(K + N(1 + log K)) time in the worst
case. The [answer generator](merges.py) works directly from the rank
formula. If r = 1 + ai + bj, the first checksum is the sum over all
i and j of (i + 1)(1 + ai + bj). It uses the identities
∑(i + 1) = K(K + 1)/2 and ∑i(i + 1) = K(K − 1)(K + 1)/3.
Swapping the axes gives the second checksum. The [tests](test_merges.py)
sort all the events of small inputs independently.

## Registered inputs

N stays fixed at 262,144. Increasing K makes each stream shorter.

| Streams | Events per stream | Blocked checksums | Striped checksums |
| ---: | ---: | ---: | ---: |
| 64 | 4,096 | `1483110154240 70752696401920` | `1116785213440 93842439208960` |
| 4,096 | 64 | `93842439208960 1116785213440` | `70752696401920 1483110154240` |
| 65,536 | 4 | `1501221350604800 85900001280` | `1219746373959680 107374510080` |

Four builds and six [inputs](merges-inputs.json.gz) yield 12 method
pairs, 12 order pairs and 16 adjacent stream-count pairs.
The [schedule](walk_measure.py) specifies eight native executions
and two per client per CPU for each case.

Run the checks from the Durante root. The second command uses
the registered capture.

```sh
python3 -B -m unittest experiments.locality.test_merges
python3 -B -m experiments.locality.merges
```

## First results with [Address](ADDRESS.md)

All 24 cases ran to completion at the highest worker limit. Across
the 12 algorithm pairs, nine had the same winner on both CPUs.
The two Address predictions got two of those nine right. No speed
ratio fell within a factor of 1.30 of both native references.
The paired control had the same scores. In contrast, the Address
predictions for **the same executable** on two different inputs
met that ratio bound on 25 of 28 pairs.

The one clear method order, Rust with 4,096 striped streams, was
reversed. The heap took 9.61 and 9.90 ms versus 12.97 and 12.82 ms
for the tree, using the means of the later worker timings. Address
predicted 13.51 ms for the heap and 5.43 and 5.46 ms for the tree.
In direct native launches the medians also favored the heap, at
9.65 and 8.06 ms versus 11.47 and 11.79 ms. The direct comparison
did not reach a 1.25× gap on both CPUs.
