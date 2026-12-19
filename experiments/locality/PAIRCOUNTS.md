# Counting pairs of equal keys

A frequency table lets a solver process each key as it arrives. Its
memory demand depends on the number of possible keys. A sorting
solution stores every input key and compares neighbors. Can one
ordinary measurement identify when the larger table costs more than
sorting the input?

## Problem

Read three unsigned decimal integers N, K and S with 1 ≤ N ≤ 524,288,
1 ≤ K ≤ 16,777,216 and 0 ≤ S < 2³². Initialize a state to S. For each
of N draws, update the state to (1,664,525 × state + 1,013,904,223)
modulo 2³². The key is the integer part of state × K / 2³². Keep the
full product before dividing. Keys range from 0 through K − 1.

Print the number of index pairs i < j with equal keys, followed by a
newline. For example, input `7 4 0` produces keys 0, 1, 3, 2, 1, 2, 1.
The three occurrences of 1 contribute three pairs and the two
occurrences of 2 contribute one. The answer is `4`.

## Solvers and checks

Both [C++20](paircounts.cpp) and [Rust 2024](paircounts.rs) use
32-bit keys and 64-bit pair counts. The `table` solver starts with
K zeroed 32-bit counters. Each new key contributes its previous count
and increments its counter. The `sorted` solver stores all N keys,
sorts them with `std::sort` or `sort_unstable` and sums r(r − 1)/2
over runs of length r. Measurements include allocation, generation,
processing, output and cleanup.

The [oracle](paircounts.py) uses a Python Counter keyed by observed
values and sums binomial coefficients. The [tests](test_paircounts.py)
also compare every pair of positions on tiny inputs. They check
non-power-of-two ranges and the case where all 524,288 keys are
equal. Its answer is 137,438,691,328. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_paircounts
```

## Registered comparisons

We use N of 65,536 and 524,288 with K of 16, 524,288 and 16,777,216.
All six inputs share seed 1,317,884,183. At fixed K, the shorter input
is a prefix of the longer one. At fixed N, the draws use identical
states and a wider range retains more high bits of each state.

The table occupies 64 bytes, 2 MiB or 64 MiB, with runtime allocation
and page policy left unchanged. Sorting stores 256 KiB or 2 MiB of
keys. Increasing K also reduces duplicates, which can affect sorting
and the length of equal runs. A change in time alone cannot identify
a cache miss or a page fault.

The four builds give 24 executable and input pairs. The 12 method
comparisons hold the compiler, N and K fixed. Another 16 comparisons
increase K by one step within each build and N. The 12 size comparisons
increase N eightfold at fixed build and K. All use the same two
clients, [Rotation](ROTATION.md) and its control, and the same
[isolated timer](TRIAL_CLOCK.md).

## Recorded results

At 65,536 draws from 16,777,216 possible keys, the Rust table took
50.026 and 51.204 ms at the later direct medians. Sorting took 2.602
and 2.284 ms. Rotation's first estimates on CPU 0 put the table ahead
at 2.061 versus 2.706 ms. [Traffic](TRAFFIC.md) put sorting ahead
at 2.716 versus 45.671 ms. For the same input the GCC table took
10.376 and 10.707 ms. Both candidates predicted 10.073 ms on CPU 0.
Equal table sizes need not imply the same cost of initialization.

Traffic recovered the faster method in all 12 direct comparisons,
up from 9. Across all four readings, 23/24 cases stayed within 1%
with each candidate. The worker's 186 unanimous decisions included
169 correct on each CPU with Rotation and 178 and 177 with Traffic.
See [the access study](ACCESS.md) for the deadlines and replay.
