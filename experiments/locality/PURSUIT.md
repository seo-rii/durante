# Minimum fuel for four riders

Each rider follows a different circular course. A gate can consume or
provide fuel. Find the least starting fuel each rider needs to cover
every payment. The riders are independent, so a solver can
finish one course at a time or advance all four riders in turn.

## Problem

Read four unsigned decimal integers N, K, S and P.

- N is a power of two from 4 through 2,097,152. Each of the four
  courses contains L = N / 4 gates.
- K is the number of visits per rider, from 1 through 2,097,152.
- The seed S ranges from 0 through 4,294,967,295.
- P is 0 for ordered storage or 1 for shuffled storage.

Course r starts at logical gate r × L, for r from 0 through 3. Each
visit pays the current gate's cost, then follows its link. At the
last gate on a course the link returns to the first. Negative costs
add fuel and there is no upper limit on tank capacity. An empty tank
is allowed. Starting fuel and the balance after each payment must be
nonnegative.

Start with x = S. Generate the gates in increasing logical order from
0 through N − 1, carrying x between courses.

```text
x = (1103515245 × x + 12345) mod 2^32
cost = 2 × floor(x / 2^24) − 255
```

For ordered storage gate i occupies slot i. For shuffled storage use
the following permutation. Store the cost and the successor's **slot**
at each slot. Both orders give the same sequence of costs per rider.

```text
u = (2654435761 × i + S) mod N
v = ((u XOR (u >> 7)) × 2246822507) mod N
slot(i) = v XOR (v >> 12)
```

Both multipliers are odd and N is a power of two. Each XOR with a
zero-filled right shift can be undone starting with the high bits.
Consequently every slot receives exactly one gate.

Print the four minimum starting amounts in course order, separated by
spaces and followed by a newline. For input `8 3 0 1` the second rider
pays 79, 173 and 79. The last rider receives 131, pays 155 and receives
131 again. The answer is `0 331 0 24`.

## Independent checks

The [C++20](pursuit.cpp) and [Rust 2024](pursuit.rs) solvers use
eight bytes per gate. Every visit reads a 32-bit successor and a
signed 32-bit cost. With K visits the absolute sum is at most
2,097,152 × 255, which fits in a signed 32-bit integer. Each rider
needs the largest cumulative cost encountered, including the initial
zero. The serial builds finish all K visits for one rider before the
next begins. The interleaved builds advance all four riders once per
loop iteration on a single thread.

The [oracle](pursuit.py) skips the storage permutation and computes
prefix sums for one lap per rider. If the net cost is positive, the
last complete lap has the highest peak among complete laps. Otherwise
the first one does. The oracle also checks the partial final lap from
its actual starting balance. The [tests](test_pursuit.py) follow
explicit links on smaller examples and buy only enough fuel to cover
each shortfall. They verify the slot permutation at all three sizes,
check the schedules and compare every solver's output to the oracle.

## Registered comparisons

All [six inputs](pursuit-inputs.json.gz) use seed 3,509,347,769 and
K = 1,234,567. Each of the four builds visits 4,938,268 gates per
input. Entries in the lap column give complete laps and additional
visits **per rider**.

| Gates | Table | Laps and tail | Starting fuel in either order |
| ---: | ---: | ---: | --- |
| 32,768 | 256 KiB | 150 + 5,767 visits | 4956 1665145 999 5618 |
| 262,144 | 2 MiB | 18 + 54,919 visits | 6694 1890378 1327037 207613 |
| 2,097,152 | 16 MiB | 2 + 185,991 visits | 215281 152554 41964 8129 |

Compare interleaved to serial in 12 pairs, shuffled to ordered in
12 pairs, and adjacent sizes in 16 pairs. Report method comparisons
by compiler too. With [the shared schedule](walk_measure.py), each
of the two CPUs runs every case eight times natively and twice per
client. Use the isolated child timer for all 576 launches. The
measured work includes table construction. A change in order also
changes the writes during setup, and a change in size changes the
number of laps. Even at fixed size and order, compilers may change
loop branches, bounds checks and register use. The [assembly
control](CHASES.md) isolates the number of independent loads more
closely.

From the Durante root, check the solvers and regenerate the input
registration at a fresh path with the registered toolchains.

```sh
python3 -B -m unittest experiments.locality.test_pursuit
python3 -B -m experiments.locality.pursuit --register /tmp/pursuit-inputs.json.gz
```

## Depth on the registered courses

Interleaving won every shuffled comparison in the
[direct capture](pursuit.json.gz). At each size for each compiler,
every interleaved native run beat every serial run on the same CPU.
Depth favored the serial version in all six comparisons on both CPUs.
Across the 96 Depth launches, the sampled `serial_pairs` counter
remained zero even though each rider's next read depends on the
successor from the previous gate.

The table shows the shuffled inputs in milliseconds. Each pair gives
CPU 0 / CPU 2. The native time is the median of eight runs on that
CPU. The Depth time is the first estimate on that CPU.

| Build | Table | Native serial | Native interleaved | Depth serial | Depth interleaved |
| --- | ---: | ---: | ---: | ---: | ---: |
| GCC | 256 KiB | 29.71 / 34.96 | 12.24 / 14.11 | 10.16 / 10.16 | 11.67 / 11.67 |
| GCC | 2 MiB | 83.69 / 84.45 | 27.32 / 29.27 | 10.67 / 10.67 | 12.22 / 12.22 |
| GCC | 16 MiB | 535.36 / 439.81 | 114.50 / 98.48 | 14.70 / 14.70 | 16.18 / 16.18 |
| Rust | 256 KiB | 26.27 / 32.23 | 7.97 / 8.82 | 5.31 / 5.32 | 5.36 / 5.37 |
| Rust | 2 MiB | 86.10 / 85.88 | 25.37 / 25.88 | 7.78 / 7.78 | 7.83 / 7.83 |
| Rust | 16 MiB | 514.19 / 432.73 | 107.70 / 88.57 | 17.36 / 17.36 | 17.47 / 17.46 |

The ordered 16 MiB GCC serial case took 22.07 / 19.56 ms natively
and 12.34 / 12.34 ms in Depth. Shuffling multiplied its native time
by more than 22 on each CPU. Depth predicted a factor of 1.19.
Across both layouts, 4 of 12 interleaved-to-serial ratios, 1 of 12
shuffled-to-ordered ratios and 9 of 24 individual times were within
a factor of 1.30 on both CPUs. The [full-width pointer
test](SPOKES.md) checks whether independent walks are visible
when each loaded value is itself the next address.

Replay the fixed observations from the Durante root. The module
checks the registered sources, clients, schedule and outputs.

```sh
python3 -B -m experiments.locality.pursuit
```

## Replaying the same six reversals

[Cursors](CURSORS.md) follows both the link and its loaded payload.
All six shuffled cases now favor interleaving on both CPUs and on
both repeats. With the GCC program on CPU 0 it estimated 28.63,
83.31 and 423.52 ms for serial walks and 16.01, 30.20 and 85.30 ms
for the corresponding interleaved ones. With Rust the largest case
gave 428.69 and 86.32 ms. The two native medians for that serial
walk differed by more than 81 ms. The replay keeps both medians
and the original binary digests. These cases informed the change.
