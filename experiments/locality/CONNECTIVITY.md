# Connectivity as stations open

The network gains one station at a time. Both implementations maintain
the same components by size. One follows the parent links as they
stand. The other shortens paths during each search.

## Problem

Read two unsigned decimal integers N and S. The network has
1 ≤ N ≤ 131,072 stations and 0 ≤ S < 2³². Start with no stations
and set the generator state to S.

For each t from 1 through N, open station t − 1. For each power of
two w in increasing order for which 2w divides t, add an undirected
edge between t − 2w and t − w. All edges remain in place. For example,
at t = 4 the new links are (2, 3) and (0, 2). All four stations then
belong to one component.

After adding that step's edges, answer 16 queries. Draw two station
numbers per query by the following rule. For each draw update the state
to (1,664,525 × state + 1,013,904,223) modulo 2³², then use
⌊state × t / 2³²⌋. Keep the generator state across steps.

Number the queries from 1 to 16N. Add the query number to the answer
if the two stations are connected at that step, including a query
from a station to itself. Print the sum in decimal and a newline.
For example, `3 0` gives `930`. The largest possible sum is at most
2²¹ × (2²¹ + 1) / 2, which fits in 64 bits.

## Searches

Each link joins two complete adjacent blocks of equal size. The
[GNU C++20](connectivity.cpp) and [Rust 2024](connectivity.rs) programs
both break ties in favor of the left root. Both store 32-bit parents
and sizes. A block of 2ᵏ stations has height k under `plain`.
With `halve`, each visited vertex first points to its grandparent and
the search advances to that grandparent. This replaces later dependent
loads with earlier writes. The number of links, queries and generator
steps stays fixed.

The [study](connectivity.py) compiles C++ with
`g++ -std=c++20 -O2 -static -Wall -Wextra -Werror` and Rust with
`rustc --edition 2024 -O -Dwarnings`. Only the second method adds
`-DHALVE` or `--cfg halve`. Each size gives two same-compiler comparisons.
Each build also gives two adjacent-size comparisons. All three inputs
use S = 2,961,053,605, so each smaller run is an exact prefix of the
larger run.

## Independent answers

At step t the components partition [0, t) into blocks whose lengths
are the set bits of t in decreasing order of place value. Appending
a singleton and merging equal trailing blocks reproduces a binary
increment. For a vertex v < t the most significant bit where v and t
differ is a 1 in t and a 0 in v. If its index is k, their higher bits
agree and v lies in the block of length 2ᵏ. The oracle compares
`(v ^ t).bit_length()` for the two vertices. It needs no graph or
disjoint sets.

| Stations | Queries | Sum of successful query numbers |
| ---: | ---: | ---: |
| 4,096 | 65,536 | 1,145,063,202 |
| 32,768 | 524,288 | 72,432,358,709 |
| 131,072 | 2,097,152 | 1,160,190,903,585 |

The [tests](test_connectivity.py) build the graph explicitly and check
every pair for each t from 1 to 33. They also compare all four native
programs with graph searches on small examples and check malformed
inputs. To verify those tests and recompute the three longer sums from
the Durante root, run

```sh
python3 -B -m unittest experiments.locality.test_connectivity
python3 -B - <<'PY'
from experiments.locality import connectivity
for n in connectivity.SIZES:
    observed = connectivity.total(n, connectivity.SEED)
    assert observed == connectivity.ANSWERS[n], (n, observed)
    print(n, observed)
PY
```
