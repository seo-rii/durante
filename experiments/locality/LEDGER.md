# Overdrafts on shared account histories

A family has four accounts that inherit the same opening transactions.
Each account then has its own history. An auditor requests the current
balance of one account at a time, sometimes returning to the same
account or a sibling. Count requests that find a negative balance and
total the overdraft amounts weighted by request number.

## Problem

Read five unsigned decimal integers F, A, Q, S and P.

- F is the number of families. It is a power of two from 1 to 65,536.
- A is the number of active families. It is a power of two from 1 to F.
- Q is the number of requests, from 1 to 262,144.
- S is a seed from 0 to 4,294,967,295.
- P is 0 for ordered storage or 1 for shuffled storage.

Each family has 64 immutable entries. For family f, numbered from
zero, the logical entry at offset j has index 64f + j. Offsets 0
through 15 form the opening history in chronological order. The four
branches begin at offsets 16, 28, 40 and 52, each immediately following
offset 15 in its own history. Each branch contains 12 consecutive
entries. Every balance starts at zero and includes the 16 opening
changes and all 12 changes on the selected branch.

Start x at S. For each of the N = 64F entries in increasing logical
index order, advance once and assign the signed change. Carry x across
family boundaries.

```text
x = (1664525 × x + 1013904223) mod 2^32
change = floor(x / 65536) − 32768
```

Each entry stores its change and the physical slot of its predecessor.
Offset zero has predecessor N, outside the table. Ordered storage maps
index i to slot i. Shuffled storage uses the permutation below.

```text
u = (2246822519 × i + S) mod N
v = ((u XOR (u >> 11)) × 3266489917) mod N
slot(i) = v XOR (v >> 7)
```

Multiplication by an odd number permutes residues modulo a power of
two. Each XOR with a zero-filled right shift can be inverted from
high to low bits. Both layouts therefore store exactly one record
per slot and represent the same balances.

For i from 0 through Q − 1, let r = (2654435761 × i + S) mod (4A).
Request branch r mod 4 in family floor(r / 4). If its balance B is
negative, increment the count and add (i + 1) × (−B) to the total.
Print the count and total as decimal integers separated by one space
and followed by a newline.

For example, `1 1 7 42 1` selects branches 2, 3, 0, 1, 2, 3 and 0.
Branches 2 and 3 have balances −74,219 and −39,610. Their overdrafts
contribute 74,219 × (1 + 5) and 39,610 × (2 + 6). The answer is
`4 762194`.

## Solvers and checks

Both the [C++20](ledger.cpp) and [Rust 2024](ledger.rs) solvers build
the entire table. The direct method follows 28 links per request and
sums the changes. The cached method stops when it finds an entry with
a known balance or reaches the beginning of the history. It then
unwinds the saved path in chronological order and stores every new
balance in a separate array. Sibling accounts reuse the opening
balance even when each account appears only once.

The absolute balance on any path is at most 28 × 32,768 = 917,504.
The most negative signed 32-bit integer can safely mark an unknown
balance. The weighted total is at most 917,504 × Q × (Q + 1) / 2,
which fits in a signed 64-bit integer.

The [oracle](ledger.py) reads the logical changes in generation order,
sums each opening once and adds each branch separately. It inverts
the request permutation modulo 4A to find each account's first request
and sums later priorities as an arithmetic progression. The
[tests](test_ledger.py) independently follow physical links and
generate requests in forward order. They cover incomplete rounds,
an exact zero balance, a total above 32 bits and malformed inputs.

## Six inputs

Use F = 65,536, Q = 262,144 and S = 3,051,649,555 in both layouts.
The table holds 4,194,304 entries of eight bytes each, or 32 MiB.
The cached method also allocates 16 MiB for balances. Every input
requires 7,340,032 direct visits. Since every active branch is
queried, the cached method computes 64A distinct entry balances.

| Active families | Requests per account | Distinct entries queried | Count | Weighted total |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 4,096 | 1,024 | 135,168 | 903,462,443,163,648 |
| 2,048 | 32 | 131,072 | 130,208 | 1,380,776,741,012,288 |
| 65,536 | 1 | 4,194,304 | 131,153 | 1,377,694,362,367,679 |

Compare methods on 12 pairs, layouts on 12 pairs and neighboring
active family counts on 16 pairs. In the last comparison the size
refers to the active population. The allocated table stays fixed.
Changing A affects both reuse and the set of balances queried.
Changing P can also change the cost of constructing the table.
Include construction, allocations and process launch in each reading.

The [shared schedule](walk_measure.py) keeps the four builds adjacent
within each native comparison, reversing the order on the second
CPU. Each CPU runs every case eight times natively and twice with
each of two clients. All 576 launches use the isolated child timer.
Use identical model parameters and the same 16–2,048 ms deadline
grid across all six inputs.

## First observations

The [Cursors](CURSORS.md) client recognized the GCC direct walk
through a record with an index and a payload. For 16 shuffled
families it predicted 550.81 ms. Eight native runs on each CPU
gave medians of 77.48 and 155.36 ms. The same path revisits just
1,024 scattered entries. Rust used a different exit check and the
estimate at 65,536 shuffled families was 66.20 ms. The CPU medians
were 517.29 and 819.29 ms.

A second acquisition reversed the order of CPUs. The corresponding
native times were 83.31 and 116.28 ms for GCC and 514.71 and
732.05 ms for Rust. Both first estimates were unchanged to
0.01 ms. The second acquisition is separate sensitivity evidence.
The first acquisition still supplies every direct reference. Neither
CPU order explains away the discrepancy. [Resident](RESIDENT.md)
rechecks this panel after accounting for reuse and stack comparisons.

[Resident](RESIDENT.md) predicts 68.51 ms for the GCC direct walk
at 16 shuffled families and 711.08 ms for the Rust direct walk at
65,536. Across both builds and both compilers, the slowest estimate
at 16 is less than a quarter of the fastest for the corresponding
build at 65,536, comparing repeats on each CPU separately.
