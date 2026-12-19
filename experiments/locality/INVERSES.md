# Compute modular reciprocals in a batch

How much time does a single pass of extended Euclid save when most
of the individual divisions would already be cheap?

## Problem

Read three unsigned decimal integers `N M S`. The count N is 1 through
196,608. The distribution M is 0 or 1. S is a 32-bit seed. Use the
prime p = 754,974,721.

Generate N residues in order. Advance S before each residue by setting
S to (1,664,525 × S + 1,013,904,223) mod 2³². If S is divisible by
32, the residue is zero. Otherwise use one of these rules.

* For M = 0, use 1 + (⌊S / 32⌋ mod 4).
* For M = 1, use 1 + (S mod (p − 1)).

For each nonzero residue x, find y in [1, p − 1] with xy ≡ 1 mod p.
Use y = 0 for x = 0. Print the sum of y and the sum of i × y, where
i starts at one. Separate the totals by a space and end the line with
a newline. The sums are exact. The larger bound (p − 1)N(N + 1)/2
is below 2⁶⁴.

For input `3 0 5`, the residues are 0, 4 and 3. Their reciprocals
are 0, 566,231,041 and 503,316,481. Print `1069547522 2642411525`.

## Solvers

The [C++](inverses.cpp) and [Rust](inverses.rs) programs generate the
same array and accumulate the same checksums after inversion.

* **Single** runs the extended Euclidean algorithm on p and each
  nonzero residue. The coefficient of the residue at gcd 1 gives
  its inverse modulo p. Small repeated inputs need few divisions.
* **Batch** stores the product of the preceding nonzero residues
  at each position. Invert the final product once with extended
  Euclid. Walk backwards, skipping zeros. At each nonzero x, the
  running inverse is 1/(P × x), where P is the saved product.
  Multiplying by P gives 1/x. Multiplying the running inverse by x
  prepares 1/P for the previous position. The empty product is one.

The single method uses O(N log p) time in the worst case. The batch
method uses O(N + log p) time with an additional array of N products.
Each modular product is below p² and fits in 64 bits.

## Independent answers

The [oracle](inverses.py) computes each y as x to the power p − 2
modulo p. For nonzero x this follows from Fermat's little theorem.
For zero the positive exponent yields the required zero. The
[tests](test_inverses.py) check primality by trial division, compare
with direct modular inversion and verify each nonzero product. The
compiled solvers also handle a single zero, a zero at the end, and the
largest nonzero residue.

## Registered cases

S = 5 puts zeros at positions 1, 33, 65 and so on in both distributions.
The smaller arrays are prefixes of the larger arrays within each
distribution.

| Count | Distribution | Sum | Position-weighted sum |
| ---: | --- | ---: | ---: |
| 2,048 | Small | 717,729,302,464 | 735,720,853,407,680 |
| 2,048 | Scattered | 751,997,194,552 | 765,898,689,696,697 |
| 32,768 | Small | 11,483,668,839,424 | 188,160,687,028,075,520 |
| 32,768 | Scattered | 11,982,300,819,008 | 196,468,030,151,682,379 |
| 196,608 | Small | 68,902,013,036,544 | 6,773,417,030,122,137,600 |
| 196,608 | Scattered | 71,957,545,728,430 | 7,069,665,821,788,804,295 |

Four builds and six inputs give 12 method pairs, 12 distribution pairs
and 16 adjacent size pairs. The [schedule](walk_measure.py) uses eight
native launches and two launches per client on each CPU for each case.

Run the tests and replay the registered capture from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_inverses
python3 -B -m experiments.locality.inverses
```

## First measurement with [Branches](BRANCHES.md)

At N = 196,608, single inversion won on small residues and the batch
method won on scattered residues in both languages. Branches caught
both switches. For GCC on the small residues it gave the single
method only a 0.336 ms lead. The later worker means put the lead
near 2 ms. Times below are in milliseconds. The first estimates on
the two CPUs agree at the displayed precision.

| Input | Method | CPU 0 | CPU 2 | Branches |
| --- | --- | ---: | ---: | ---: |
| Small | Single | 3.921 | 3.974 | 5.211 |
| Small | Batch | 6.069 | 5.932 | 5.547 |
| Scattered | Single | 17.503 | 17.433 | 18.457 |
| Scattered | Batch | 6.611 | 7.212 | 5.751 |

Across both compilers the meter got 6/6 clear worker orders. Seven
of 12 method ratios and eight of 24 individual times were within
a factor of 1.30 on both CPUs. The [direct runs](TRIAL_CLOCK.md)
gave 8/8 clear orders, 6/12 ratios and 6/24 times.
