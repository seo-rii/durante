# Length covered by overlapping intervals

Read three unsigned decimal integers `N W S`. Generate N half-open
intervals on a line of N × W unit cells. Print the number of cells
covered at least once and the number covered at least twice, separated
by a space and followed by a newline. Identical intervals count separately.

N is between 1 and 131,072 inclusive. The scale W is between 1 and 64
inclusive. The seed S fits in 32 bits. Each draw updates S to
(1,664,525 × S + 1,013,904,223) modulo 2³² and returns the new value.
For each interval, draw A and B in order. Let L be the floor of
A × N / 2³² and D be one plus the top two bits of B. The interval
starts at W × L and ends just before W × min(N, L + D).

For `5 2 2` the intervals are [2, 6), [0, 6), [6, 8), [2, 6) and
[4, 10). The cells covered at least twice run from 2 through 7.
The output is `10 6`.

## Two approaches

Both the [C++](spans.cpp) and [Rust](spans.rs) programs generate the
endpoints in input order. They wrap the generator state to 32 bits
and use a 64-bit product for A × N.

* **Diff** adds one at each start and subtracts one at each end
  in a signed difference array. The prefix sum gives the coverage
  of each cell. The last slot at N × W returns the sum to zero.
  The array requires 4 × (N × W + 1) bytes.
* **Sweep** sorts 2N events by position. A low bit distinguishes
  starts from ends. Each gap between successive events contributes
  its width at whichever coverage thresholds the active count reaches.
  Events at the same coordinate have zero gap. The event list takes
  8N bytes.

The active count cannot exceed N, and both output lengths are at most
8,388,608. Even the largest encoded endpoint fits in 25 bits.

## Matched inputs

Use seed 2,718,281,828 throughout. Scaling all coordinates preserves
the ordering and ties of every event. It also scales both answers
and the distance between distinct indices in the difference array.

| Intervals | Event list | W = 1, covered / doubled | W = 64, covered / doubled |
| ---: | ---: | ---: | ---: |
| 2,048 | 16 KiB | 1,883 / 1,463 | 120,512 / 93,632 |
| 16,384 | 128 KiB | 15,025 / 11,666 | 961,600 / 746,624 |
| 131,072 | 1 MiB | 120,333 / 93,494 | 7,701,312 / 5,983,616 |

The [oracle](spans.py) paints at most four cells per interval before
scaling. Each unscaled cell expands to W cells with identical coverage,
so the oracle can stop counting at two and multiply each total by W.
The [tests](test_spans.py) check this against explicit membership of
every expanded cell on small cases. They rebuild the four programs,
verify the [input registration](spans-inputs.json.gz) and compare
all 24 outputs to the oracle. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_spans
```
