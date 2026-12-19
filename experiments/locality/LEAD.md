# Winning streaks with a score bonus

Can one meter reading predict the difference between branching and
arithmetic when a comparison reads two arrays and controls the next
round's score? Compare the same games in different orders. Check the
effect of win frequency separately. Keep the ordinary v15 prices and
all runtime settings fixed.

## Problem

Read n rounds of home and away scores and q bonuses. For each bonus
start with a streak of zero. A home win increments the streak and
earns (home score + bonus) times the new streak. A draw or loss resets
the streak to zero and earns nothing. Sum points over all rounds and
bonuses modulo 2⁶⁴. Print the unsigned result in decimal with a newline.

For home [2, 5, 4, 6, 1, 7] and away [0, 1, 4, 3, 8, 1] the streaks
are [1, 2, 0, 1, 0, 1]. Bonus 0 yields 25 points and bonus 10 yields
75 points. The result for these two bonuses is 100.

Use little-endian unsigned 32-bit words. Supply n and q, n home
scores, n away scores and q bonuses in that order. Both lengths are
positive and nq ≤ 2²⁴.

## Methods

Compile [lead.cpp](lead.cpp) at `-O2 -static` with GCC and Clang.
Both methods replay the games in order for each bonus, widening the
score before addition and multiplication.

* **Branch** updates the streak and adds points on wins. It clears
  the streak on draws and losses.
* **Mask** increments the streak and applies an unsigned mask that is
  all ones on wins and zero otherwise. It accumulates points on every
  step using the masked value.

These labels describe the source. Either compiler can select its own
branches, conditional moves and other optimizations.

## Controls

* Use n = 3,072, 98,304 and 1,572,864. The score arrays together
  occupy 24 KiB, 768 KiB and 12 MiB. Set q to 4,096, 128 and 8
  respectively. Each execution visits exactly 12,582,912 games.
  Input costs vary with size.
* For each team use one copy of every rank from 0 through n − 1,
  mapping rank j to floor(j(2³² − 1)/(n − 1)). Draws occupy the lowest
  eighth of the ranks. Above them pair each home rank with the away
  rank m positions ahead, wrapping within that upper range. This
  makes the top m home scores wins. Use m = n/2 and n/4.
* Within a win rate, preserve paired scores and preserve ascending
  home rank within both wins and non-wins. In `sorted` order the wins
  come last. For `short`, `long` and `mixed`, shuffle a binary sequence
  of non-wins followed by wins, maintaining the specified win rate.
  Repeat the resulting pattern of length 96, 1,536 or n respectively
  to fill the array. Only the outcomes repeat. Each team still plays
  every score once. The run lengths and final points can change.
* Use seed 0x7a3ce4f1 XOR the period XOR n/m for the shuffle. Every
  order and both rates at a given size use the same bonuses. Start
  with zero and 2³² − 1, then draw 32-bit words using the seed XOR n.
* The [generator](lead.py) adds each winning score q times and the
  sum of bonuses once, weighted by the streak. The [independent
  oracle](test_lead.py) measures distance from the previous non-win
  and computes each bonus separately. Tests verify the paired score
  streams, exact periods, win and draw counts and complete answers.

## Measurement

Follow the [four-build protocol](TRIALS.md). Use 24 inputs and
four executables. This gives 96 combinations, 1,536 native launches
and 768 metered launches. Score 48 method ratios (mask / branch),
48 period ratios (mixed / short and mixed / long), 24 mixed / sorted
ratios and 48 win-rate ratios (quarter / half). Report method choices
by compiler and period effects by build. Compare a first CPU reading
and a single estimate with the same later seven native readings for
the method choice. Keep slowdowns and results below threshold in
separate denominators.

Run `python3 -B -m experiments.locality.lead` at the repository root
to replay the frozen data. Append `--register` and a fresh path to
rebuild the registration. Run
`python3 -B -m unittest experiments.locality.test_lead experiments.locality.test_walk_measure`
to verify the cases, oracle and shared schedule.

## Frozen outcome

The [2,304 launches](lead.json.gz) used the [four-build schedule](TRIALS.md).
The candidate was fixed as `ADAPTIVE` before timing. A change in score
shows the control followed by the candidate.

| Comparison | Ratio within factor 1.30 | Stable order | At least 2× | Kept below 2× |
| --- | ---: | ---: | ---: | ---: |
| Mask / branch | 8 → 20 of 48 | 8/8 | 0/4 | 44/44 |
| Mixed / repeated | 31/48 | 11/17 | 0/9 | 37/37 |
| Mixed / sorted | 15/24 | 8/9 | 0/5 | 18/18 |
| Quarter / half | 45/48 | 5/5 | 0/0 | 48/48 |

For absolute times the control was within a factor of 1.30 on
29/96 cases and the candidate on 64/96. The largest
candidate change between repeat estimates was 0.043%. Child CPU
time for 384 metered launches per arm was 37.478 s and 37.603 s.

The later seven native readings agreed on 39/48 method orders.
First CPU measurements got 29/39, the control 14/39 and the candidate 20/39.
The respective method ratio counts within 1.30 were 35, 10
and 20 out of 48.

At 98,304 games and half wins, GCC's branch took 53.6 and
53.7 ms on mixed outcomes compared with 11.7 and 11.9 ms on
sorted outcomes. The first candidate readings on CPU 0 were
17.4 and 10.7 ms. The change preserves the ordering here but
misses a large part of the penalty. Concurrent load on the two
SMT siblings was 43% and 39% averaged over acquisition. Only
eight method orders are stable under the full range test.
