# A long chain of dependent integer updates

How does the meter price a loop in which each multiplication needs the
previous sum? The same input also lets a solver combine several steps into
one. The study compares the benefit of this change and the cost of
extending each chain.

## Problem

Read four unsigned decimal integers N, A, B and X. N ranges from 0 to
1,000,000,000 inclusive. The other three values range from 0 to 2⁶⁴ − 1
inclusive. Repeat the assignment X ← (A × X + B) mod 2⁶⁴ exactly N times.
Print the final X in decimal followed by a newline. When N is zero, print
the initial X.

For example, input `3 2 1 5` visits 11, 23 and 47. The output is `47`.

## Programs and oracle

The [C++20](affine.cpp) and [Rust 2024](affine.rs) programs both read
the coefficients and seed at run time. C++ uses unsigned 64-bit
arithmetic and Rust uses explicit wrapping operations.

* `direct` applies the given recurrence once per iteration.
* `composed` starts with M = A and C = B. Applying the map X ↦ M × X + C
  twice gives M² × X + M × C + C. Three successive doublings therefore
  give a map for eight steps. The solver applies that map ⌊N/8⌋ times
  and uses the original recurrence for the remaining N mod 8 steps.

The [builds](affine.py) use static GCC at `-O2` and Rust at `-O`.
The second method adds `-DCOMPOSED` or `--cfg composed`. The compilers
can optimize both loops freely. The [Python oracle](affine.py) raises
the matrix with rows (A, B) and (0, 1) to power N by binary
exponentiation modulo 2⁶⁴. Applying it to the column (X, 1) gives the
answer in logarithmic time.

## Registered comparisons

The [three inputs](affine-inputs.json.gz) fix A = 6364136223846793005,
B = 1442695040888963407 and X = 15875664120729256737. N takes the
values 32,000,003, 250,000,005 and 960,000,007. Their tails contain
three, five and seven updates respectively.

The six method pairs hold compiler and N fixed. The eight adjacent
size pairs hold the build fixed. Each of the twelve cases uses eight
native runs and two runs each with the control and rotation candidate
on each of CPUs 0 and 2. The study uses the isolated timer and the
shared four-build schedule. The [worker registration](affine-requests.json.gz)
covers the same binaries and ASCII inputs at CPU limits of 16, 32, 64,
128, 256, 512, 1024 and 2048 ms.

The [unit tests](test_affine.py) verify the registered inputs, oracle,
pairings and schedule. All four builds run on small examples covering
wraparound, every tail length, zero steps and malformed input. Run
them from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_affine
```

## First measurements

With [Rotation](ROTATION.md), the six method orders, six method
ratios and eight input growth ratios were all correct or within
a factor of 1.30 on both direct CPU schedules. None of the twelve
individual times passed the same two-core factor check. For example,
the 960,000,007-step direct GCC loop took 1,231 and 1,797 ms at
the two later native medians. The first estimate on CPU 0 was
991 ms. Its eight-at-a-time counterpart took 151 and 198 ms versus
a first estimate of 125 ms.

With the worker's later CPU means as the reference, all twelve times
and six ratios were within a factor of 1.30. All four later votes
agreed on every one of the 96 deadline decisions. Rotation predicted
94 correctly on each CPU and missed two timeouts. It reproduced 15
of 16 sole winners. Each first native vote matched 96/96 and 16/16.
The two timing protocols have separate launches and reference runs.

```sh
python3 -B -m experiments.locality.trial_replay --affine
python3 -B -m experiments.locality.trial_worker --affine
python3 -B -m experiments.locality.trial_limits --affine
```
