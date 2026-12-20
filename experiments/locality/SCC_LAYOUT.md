# Vertex layout with the same search order

The [first graph comparison](PROSPECTIVE.md) changed which edges
were present. It also changed the sizes of components and the possible
depth of a search. Here the same graph gets two numberings. For the
largest graph with local edges, renumbering alone increased the
native median by **30% to 43%** across the two storage formats and
two CPUs. The worker clock predicted at most a 3% increase.

## Fixed work

For each [registered graph](districts.py), draw its three outgoing
arcs per vertex in the original order. Choose a bijection from old
to new vertex numbers. Use the identity or a shuffle seeded with
`0x6e414d45 ^ n`. The same shuffle applies to both graph shapes.

* Move source row `u` to row `order[u]` and map every destination
  through the same permutation. Keep all repeated arcs in order.
* Start searches in `order`. Build the transpose by visiting the source
  rows in `order` too. This preserves the order of incoming edges,
  including duplicate entries. Both depth-first searches see the same
  logical operations, including pushes, pops and component boundaries.
* Compare a vector of growable lists with compressed sparse row (CSR)
  storage. The latter counts incoming edges, computes offsets and
  fills each interval from the front. The change of storage also
  changes the construction work and the allocation pattern.

The [two Rust builds](scc_layout.rs) take little-endian 32-bit
words. The first word is the vertex count n, followed by n words
for the permutation, then n rows of three destinations in physical
order. They reject missing or extra data, invalid permutations and
destinations outside the graph. The [tests](test_scc_layout.py)
undo the mapping in both directions and compare small answers with
transitive closure. The full-size answers use the original independent
path-based solver.

The [control](scc_layout.py) has 12 inputs, two builds and two
CPUs. Each combination has eight native launches and two per
diagnostic client, totaling 576 launches. We use the same direct
clients and runtime as the original graph controls. The input now
contains the graph itself. Timing includes reading and validating
the input and building the transpose. Absolute times are specific to
this test.

## Results at 65,536 vertices

Each cell is in milliseconds. The native columns give the median of
eight runs. The estimates use the public worker conversion applied
to the first direct Dispatch report on that CPU. No problem or
layout selects a different price.

| Storage | Edges | Numbering | Native 0 | Estimate 0 | Native 2 | Estimate 2 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Nested | Local | Identity | 22.405 | 15.393 | 21.309 | 15.388 |
| Nested | Local | Shuffled | 29.086 | 15.825 | 30.444 | 15.825 |
| Nested | Global | Identity | 31.811 | 15.724 | 31.372 | 15.719 |
| Nested | Global | Shuffled | 30.675 | 16.048 | 35.830 | 16.047 |
| CSR | Local | Identity | 11.585 | 8.410 | 11.370 | 8.419 |
| CSR | Local | Shuffled | 15.615 | 8.420 | 15.214 | 8.417 |
| CSR | Global | Identity | 15.102 | 8.628 | 15.113 | 8.632 |
| CSR | Global | Shuffled | 16.299 | 8.639 | 16.209 | 8.623 |

For local edges the two numberings changed the measured instruction
count by less than 0.02% in each comparison. The native slowdown
persisted with contiguous storage. For unrestricted edges the native
effect was smaller and even changed sign across CPUs for nested
storage. These results isolate sensitivity to numbering. They do
not measure cache misses or identify a single cause for the original
worker error. Both CPUs share a host.

## Replay

Run from Durante with the registered archives. The first command
reports both direct clients with their original prices. The second
replays the table above, preserving twice the native median and the
worker estimate as integer nanoseconds.

```sh
export PYTHONPATH="$PWD:$PWD/tests"
python3 -B -m experiments.locality.scc_layout > layout.json
python3 -B -c 'import json; from experiments.locality.scc_layout import worker_times; print(json.dumps(worker_times()))'
python3 -B -m unittest experiments.locality.test_scc_layout
```

For a fresh run set `DRRUN`, `BASE` and `PLUS` to the direct runtime,
Control and Dispatch builds used for the graph experiment. The
client paths must have equal lengths. Use new paths under `OUT`.

```sh
python3 -B -m experiments.locality.scc_layout --register "$OUT/inputs.json.gz"
python3 -B -m experiments.locality.scc_layout --capture "$OUT/layout.json.gz" \
  --drrun "$DRRUN" --base "$BASE" --plus "$PLUS"
```
