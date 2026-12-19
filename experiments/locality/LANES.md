# Travel times through scheduled gates

A trip may start as soon as its departure time arrives. After each
leg it must wait if the next gate has yet to open. Compute the total
time spent travelling and waiting, and the same total weighted by
departure order. Trips do not interfere with each other.

## Input and output

Read four unsigned decimal integers `N W G S`. There are 1 to
2,097,152 trips, W routes from 1 to 1,024, and G gates per route
from 0 to 8. W must divide N. S is a 32-bit seed.

Trip i departs at time i on route i mod W. Trips and routes start
at zero. Generate the first gate on each route in increasing route
order, then the second on each route, and so on. Each draw first
updates S to (1,664,525 × S + 1,013,904,223) mod 2³² and returns S.
For each gate draw twice. The high eight bits of the first draw
give the travel time d for the leg ending at that gate. Multiply
the second draw by N and divide by 2³², rounding down, to obtain
the opening time b.

Starting with t = i, update t to max(t + d, b) at every gate on
the trip's route. For each trip its duration Dᵢ is the final t
minus i. Print ∑ Dᵢ and ∑ (i + 1)Dᵢ, separated by one space and
followed by a newline. A trip with no gates has duration zero.

For `8 2 1 7161`, the two routes have gates (2, 6) and (3, 5).
The durations are 6, 4, 4, 3, 2, 3, 2 and 3. Print `27 104`.

## Two traversal orders

The [C++](lanes.cpp) and [Rust](lanes.rs) programs keep one 32-bit
arrival time per trip. They traverse this array once per gate and
write each new time back to the same slot.

* **Route** takes one gate description and applies it to all trips
  on that route before moving on. Successive times are 4W bytes apart.
* **Sweep** processes departures in order, reusing the W gate
  descriptions for every group of W consecutive trips. Its writes
  are contiguous.

Both methods do NG updates, generate WG gate descriptions, and
finish with the same sequential reduction. Under the input bounds
each arrival is at most N − 1 + 8 × 255, below 2³². The weighted
sum is bounded by (N + 2,040) × N(N + 1)/2, below 2⁶³.

## Independent answers

The [oracle](lanes.py) walks each route's gates backwards. Let L
be the total travel time and F the largest opening time plus all
remaining travel after that gate. Take F = 0 for an empty route.
Trip i finishes at max(i + L, F). Every gate places a lower bound
on the final arrival, and only the latest such constraint can
delay a trip past i + L.

On route r, trip r + kW has duration L + max(0, F − L − r − kW).
The extra waiting times form a decreasing arithmetic progression
until they reach zero. The oracle sums its positive terms and
their departure-weighted contributions with the formulas for
∑ k and ∑ k². It performs O(W(G + 1)) work for all N trips.
The [tests](test_lanes.py) simulate individual trips on smaller
inputs and check the six larger answers on every build.

## Input pairs

Use G = 8 and S = 1,518,276,917 throughout. At each size, compare
one route (4-byte stride) to 1,024 routes (4,096-byte stride).
Changing W also changes the gate descriptions, the inner loop
lengths and the answers. The method pair at a fixed W holds the
gates and answers constant. Neither implementation forces a
particular compiler instruction sequence.

| Trips | Arrival array | Updates | Trips per route at W = 1,024 |
| ---: | ---: | ---: | ---: |
| 8,192 | 32 KiB | 65,536 | 8 |
| 131,072 | 512 KiB | 1,048,576 | 128 |
| 2,097,152 | 8 MiB | 16,777,216 | 2,048 |

Each of the four builds processes all six inputs. The shared
[schedule](walk_measure.py) makes 12 method comparisons, 12 input
comparisons and 16 adjacent size comparisons.

```sh
python3 -B -m unittest experiments.locality.test_lanes
```
