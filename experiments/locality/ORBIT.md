# Following every start in a permutation

## Protocol

The [earlier register experiment](GUARD.md) used only 65,537 starting
points, even for larger inputs. Different layouts could therefore touch
different numbers of distinct elements. For this new problem start at
**every vertex equally often**. Keep all prices, the two GCC 14 clients
and the following design fixed before collecting CPU labels. Do not
use this check to select coefficients or per-problem options.

Read a little-endian array of 32-bit unsigned integers. The header is
the vertex count n, the number of steps k and the number of full rounds.
The next n words give the successor of every vertex. For query number i
starting at zero, start at vertex i modulo n and advance k times. Output
the sum of (i + 1) times (the reached vertex + 1), modulo 2⁶⁴. Include
the full input validation, allocation, preprocessing, queries, output
and process launch in the measurements.

* Run 786,432 queries. Use n = 6,144, 24,576, 98,304, 393,216
  and 786,432. Test 5 and 23 steps. Each graph is one ring.
* Use six label orders. Traverse in sequence, shuffle within tiles of
  2,048 vertices, alternate among 16, 48 or 128 lanes, or shuffle the
  whole ring. Use a fixed seed derived from 0x42636b4f and n. Reuse
  each successor array for both values of k.
* Compare direct traversal with binary lifting for each of GCC,
  Clang and Rust on identical input. The lifting method builds each
  doubling table once and applies the set bits of k per query. Both
  methods read every entry. The access counts differ between algorithms.
  For the direct algorithm every successive layer is a permutation of
  the start vertices. Each entry is therefore read exactly k times
  per round, independent of the layout.
* Generate expected answers by rotating the ring once. Independently
  verify the input, permutation, answers and all six executables.
  Freeze source, binary, input and output hashes before measuring.
* Use the same direct wall and CPU clocks, ASLR, file input and two
  pinned cores as in the preceding study. On each CPU, run 12 native
  trials of all 360 combinations. Keep the six builds adjacent per
  input. Balance positions and ordered neighbors with a Williams
  design. Run each client twice, alternating within each pair. Reverse
  the order of cases and clients on CPU 2. Use the first prediction
  only. Count both trials for measurement cost and repeatability.
  This gives 8,640 native and 2,880 metered launches.
* Score 180 algorithm choices, 150 layout comparisons to the sequential
  traversal for **each** method, 180 step-count changes and all 360
  absolute predictions. Use the worse factor on the two CPUs, including
  ties and overlapping ranges. Report agreement within 1.30, order
  accuracy on disjoint ranges and detection of 2× and 4× slowdowns.
  For solution choice also compare the first CPU reading and the first
  prediction against the same later eleven observations. Keep every
  comparison separate by compiler as well as across the three builds.

The same host, languages and access pattern family appeared earlier.
This tests transfer to a different task and layout grid. It supplies
no new evidence on other microarchitectures or unrelated algorithms.

## Frozen results

This test followed the development of the expanded candidate in
[the 193-step study](GUARD.md). The following rows use the unmodified
control and that candidate, with the same fixed v15 prices. Later
diagnostics on these inputs have seen the results. They cannot replace
this transfer check.

| Agreement on both cores | Control | Expanded |
| --- | ---: | ---: |
| Absolute time within 1.30 | 24/360 | 33/360 |
| Algorithm ratio within 1.30 | 38/180 | 2/180 |
| Algorithm order with disjoint CPU ranges | 51/60 | 52/60 |
| First prediction and later native order | 110/163 | 102/163 |
| Direct layout ratio within 1.30 | 104/150 | 77/150 |
| Direct layout order with disjoint ranges | 23/35 | 35/35 |
| Direct layout differences reaching 2× | 0/32 | 29/32 |
| Direct layout differences kept below 2× | 115/115 | 95/115 |
| Direct layout differences reaching 4× | 0/6 | 6/6 |
| Lifting layout ratio within 1.30 | 139/150 | 139/150 |
| Lifting layout order with disjoint ranges | 2/4 | 2/4 |
| Lifting layout differences reaching 2× | 0/2 | 0/2 |
| Step-count ratio within 1.30 | 109/180 | 128/180 |
| Step-count order with disjoint ranges | 96/96 | 96/96 |

The first real CPU reading got 139/163 algorithm orders right against
the later medians on both cores. The remaining 17 pairs had opposite
reference orders across the two cores. The first CPU ratio was within
1.30 on 133/180 pairs against the later medians. The corresponding
model scores were 39/180 and 1/180. This explains why reporting only
orders with disjoint ranges would give a misleading picture.

The expanded candidate greatly overstates the cost of some short
walks, while the control often misses a large memory penalty. For
example, with Clang on CPU 0 and 786,432 vertices, the lifting method
took 21.4 ms on the ordered ring and 45.9 ms on the shuffled ring at
23 steps. The control predicted 15.7 and 15.5 ms. Neither candidate
observed serial pairs there. In the direct version a processor can
start another independent query before the current one finishes.
A single continuous address chain overstates the critical path.

The 1,440 measured launches in each arm used 136.357 and 137.305 CPU
seconds respectively. Worst within-core repeat factors were 1.010 and
1.011 rounded up. These are measurement costs and repeatability on this
host. They do not establish absolute accuracy on another CPU.

## Reproduction

```sh
python3 -B -m experiments.locality.orbit
python3 -B -m unittest experiments.locality.test_orbit
```

For a new run, use the [same registration and capture options](GUARD.md#reproduction).
Keep the two compiler families, Rust, and the two algorithms separate
in the detailed output. [Relay](RELAY.md) further isolates the start
dependency with identical address order and checksum in both methods.
