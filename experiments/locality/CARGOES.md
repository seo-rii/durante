# Peak weight of overlapping cargo bookings

A warehouse needs enough capacity for the largest total weight of cargo
stored at any one time. A booking contributes its weight from arrival
up to, but excluding, departure. Departures free space before arrivals
at the same tick. Print the peak weight in grams and a newline.

## Input

Read four unsigned decimal integers separated by whitespace. The fields
are the booking count n (1 to 65,536), a 32-bit seed, a maximum duration
D (1 to 8,192), and a flag (0 or 1). This compact description keeps the
stdin small even for tens of thousands of bookings.

Start the state at the seed. Each draw replaces it with
(1,664,525 × state + 1,013,904,223) modulo 2³² and returns the new state.

1. For each index i from 0 to n − 1, draw x. Start the booking at
   ⌊i / 4⌋. The duration is 1 + (⌊x / 2¹⁹⌋ modulo D) ticks. The weight
   is 2¹⁹ + (x modulo 2¹⁹) grams.
2. For flag 1, continue the same random sequence. For i from n − 1 down
   to 1, exchange bookings i and x modulo (i + 1) using one new draw x
   per exchange. For flag 0, keep chronological order.

For input `6 0 8 1`, four bookings start at tick 0 and two more
at tick 1. The first departure is at tick 2. The peak is 4,657,719
grams at tick 1. A 64-bit total accommodates up to 65,536 bookings,
each weighing at most 1,048,575 grams.

## Algorithms

Both [C++](cargoes.cpp) and [Rust](cargoes.rs) build two solutions.

* **Heap** sorts bookings by arrival time. Before each arrival it removes
  expired loads from a min-heap ordered by departure time, then adds the
  new load. All weights are positive, so a peak occurs at some arrival.
* **Sweep** sorts two events per booking by time and signed weight.
  Negative changes come first at a tie. The maximum running sum after
  processing each event gives the peak.

The [oracle](cargoes.py) accumulates changes in one cell per tick and
scans the calendar once. [Tests](test_cargoes.py) compare that oracle
with a direct membership check for all 1,728 ordered triples of 12
small bookings. All four builds run on all twelve samples, six additional
examples and ten malformed inputs.

## Comparisons

The fixed seed is `0xAC593B20`. Increasing n extends the original sequence.
The mixed layout shuffles exactly the same bookings as the ordered layout.
Changing the duration bound preserves every weight, arrival time and
shuffle choice. The short bound is 8 ticks and the long bound is 8,192.
Generation and any shuffling are included in the work of each program.

| Bookings | Short peak count | Long peak count | Short peak grams | Long peak grams |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 25 | 3,861 | 19,138,592 | 3,030,852,968 |
| 16,384 | 26 | 12,265 | 20,183,909 | 9,625,915,987 |
| 49,152 | 26 | 16,508 | 20,435,018 | 12,972,196,455 |

The maximum number of active bookings and maximum weight may occur
at different ticks. Both solutions see the same arrivals and departures.
The short and long durations change the size of the active heap while
keeping the sweep at exactly 2n events.

The [common schedule](walk_measure.py) covers 48 executable and input
pairs, 768 native runs and 384 metered runs. There are 24 comparisons
each of sweep over heap, mixed over ordered, and long over short.
The 32 size comparisons cover adjacent sizes. Another 24 pair Rust
with GCC on the same method and input.
