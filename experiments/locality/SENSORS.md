# Peak smoothed sensor readings

A monitoring station gets readings from C sensors at each time step.
For each frame of W steps, find the highest final smoothed level across
the sensors. Sum these peaks over all frames and print the result in
units of 2⁻ᵂ.

## Problem

Read four ASCII integers N, C, W and S. The stream has N individual
readings. Both C and W lie between 1 and 32 inclusive. N is a positive
multiple of C × W no larger than 3,145,728. S is an unsigned 32-bit seed.

For zero-based reading index i, take the top 12 bits of
(S + 2,654,435,769 × i) modulo 2³². Each group of C readings gives
one observation per sensor in ascending channel order. The stream
continues across frame boundaries.

At the start of each frame reset every level to zero. For each reading
x, replace the corresponding level y with (y + x) / 2, using exact
arithmetic. At the end of the frame add 2ᵂ times the largest final
level to an integer accumulator. Print that total followed by a newline.

For example, input `2 1 2 0` gives readings 0 and 2531. The final level
is 2531 / 2 so the output is `5062`.

## Two loop orders

The [C++ program](sensors.cpp) generates the same time-ordered array for
both methods. The series version follows one sensor through an entire
frame before moving to the next sensor. The batched version updates
all sensors at one step before advancing time. Its inner loop exposes
independent operations even though each individual sensor still depends
on the previous step. Both methods run on one thread. The loop orders
also change memory access patterns and may affect compiler vectorization.

For a single channel the scaled final level is the sum of xₜ × 2ᵗ for
t from 0 to W − 1. The [oracle](sensors.py) adds these integer terms.
Each partial numerator is below 2⁴⁴ because readings are below 2¹²
and W ≤ 32. All those numerators and their power-of-two scalings are
exact in binary64. Even at the maximum frame count for a given W,
the overall sum is below N × 2¹² × 2ᵂ / W ≤ 3,145,728 × 2³⁹ < 2⁶¹.

## Comparisons

Every input uses S = `0x561234AB` written in decimal. Cross all three
values of N (262,144, 1,048,576 and 3,145,728) with both channel counts
(4 and 32) and both frame lengths (8 and 32). Changing either shape
dimension at fixed N preserves the stream and the total number of
smoothing updates. It changes the number of resets and peak reductions.

Both methods compile with GCC and Clang as static C++20 binaries at
`-O2`. The 48 cases yield 24 method comparisons within one compiler,
24 channel comparisons, 24 frame-length comparisons and 32 comparisons
of adjacent values of N. The [tests](test_sensors.py) check the 12
answers against each executable, use rational arithmetic on edge cases
and check both schedules.

```sh
python3 -B -m unittest experiments.locality.test_sensors
```
