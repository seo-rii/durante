# Choosing a knapsack table

A courier can carry at most W units of weight. Which parcels should
go into the bag to maximize their total value? A solver can spend
work in proportion to the weight limit or to the sum of all parcel
values. The same two programs face both distributions.

## Problem

Read N and W, followed by N pairs of positive integers w and v.
All fields are unsigned decimal integers. There are 1 to 256 parcels,
W ranges from 0 to 262,144 and w and v each range from 1 to 1,024.
Each parcel can be taken at most once. An empty bag is allowed.
Print the maximum attainable value in decimal followed by a newline.

```text
3 10
6 11
5 9
5 9
```

The two parcels weighing five each fit together. The answer is 18.

## Algorithms

The [C++](packs.cpp) and [Rust](packs.rs) programs both update one
table in descending order so that a newly included parcel cannot be
used a second time.

* **Weight** stores the best value attainable with capacity x. A
  parcel of weight w and value v offers best[x − w] + v for each
  x from W down to w. All entries start at zero.
* **Value** stores the minimum weight needed to reach exactly x
  units of value. Start with cost[0] = 0 and W + 1 elsewhere. Each
  parcel offers cost[x − v] + w for x from the sum of values so far
  down to v. Return the largest x whose cost is at most W.

Even adding one more parcel to the unreachable marker gives at
most 263,169. The total value fits in 262,144. Both programs use
32-bit unsigned table entries.

The [answer generator](packs.py) maintains a set of feasible
(weight, value) pairs. At each step, combine the pairs that leave
the parcel out with those that take it once. Discard a pair if
another is at least as valuable at no greater weight. Any future
addition that fits the discarded pair also fits the retained one.
The [tests](test_packs.py) enumerate all subsets on small instances,
including both 16-parcel inputs.

## Inputs

Start with s = 0x243f6a88. For each parcel advance
s = (1,664,525 × s + 1,013,904,223) mod 2³². Add one to the top
ten bits to get a number in 1 to 1,024, and add one to the next
six bits to get a number in 1 to 64. The heavy input uses these as
weight and value in that order. The valuable input swaps them.
Each size uses the same prefix of parcels. In both modes W is half
the total weight rounded down. The programs read the actual parcel
list, with no mode or seed in the input.

| Parcels | Mode | Capacity | Answer | Weight updates | Value updates |
| ---: | --- | ---: | ---: | ---: | ---: |
| 16 | Heavy | 4,257 | 340 | 59,614 | 3,595 |
| 16 | Valuable | 222 | 6,621 | 3,124 | 75,123 |
| 64 | Heavy | 16,610 | 1,594 | 1,029,883 | 59,014 |
| 64 | Valuable | 957 | 27,816 | 59,397 | 1,053,400 |
| 256 | Heavy | 64,663 | 6,682 | 16,424,658 | 1,030,899 |
| 256 | Valuable | 4,055 | 105,602 | 1,030,226 | 16,732,058 |

Updates count iterations of the inner loops. The weight solver
visits max(0, W − w + 1) cells per parcel. The value solver visits
one plus the sum of values of all earlier parcels. The measurements
also include startup, parsing, allocation, the final search and I/O.
Those costs can dominate on the smallest inputs.

The [schedule](walk_measure.py) compares 12 method pairs, 12 changes
of distribution and 16 adjacent sizes across four builds. From
the Durante root, check the solvers and replay the registered data.

```sh
python3 -B -m unittest experiments.locality.test_packs
python3 -B -m experiments.locality.packs
```

## First measurement with [Branches](BRANCHES.md)

The worker gave ten agreed method orders, including seven with a
gap of at least 25% on both CPUs. Branches got all ten orders. Eight
of the 12 ratios were within a factor of 1.30 on both cores, yet no
individual time met the same bound on both. Separate direct launches
gave 8/8 clear orders, 8/12 ratios and 8/24 individual times.

At N = 256 the GCC programs switched their order. The table shows
the later worker means and the device's first time, in milliseconds.
Both first estimates agree to three decimals.

| Input | Table | CPU 0 | CPU 2 | Branches |
| --- | --- | ---: | ---: | ---: |
| Heavy | Weight | 27.305 | 16.826 | 16.950 |
| Heavy | Value | 3.072 | 2.901 | 2.271 |
| Valuable | Weight | 3.597 | 3.269 | 2.261 |
| Valuable | Value | 25.807 | 16.169 | 17.512 |

The first and fourth rows illustrate the variation in the native
reference. For the heavy weight table the estimate was within 1%
on CPU 2 and more than 1.60× away on CPU 0.
