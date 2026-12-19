# CPU estimates with a captured comparison index

[Run one program](TRIAL_RUN.md) with the pinned bare development
client. Its SHA-256 is
`4bf99b1cf5b15659f9bbea9102dccced1828c7068ed31db7eaf5d89b9053d270`.
The [same price table](model.json) applies to every binary and input.
The meter does not receive the expected time, compiler, problem name
or deadline. The CLI compares the estimate with a limit after the
guest exits and its output and measurements pass validation.

## What changed

* In a search loop a comparison can read a pivot and a conditional
  move can write the result back to that index. If the base survives,
  save the full index **before** the compare in the existing thread-local
  slot. The successor can now account for the movement of the address
  on either outcome. A rewritten base still invalidates the sample.
  No new application memory read is needed.
* On a fixed sparse read stride the [previous meter](LAYOUT.md) could
  recognize the change of offset in a line, then lose the distinction
  on a new page. Keep evidence separately for both sampled expressions.
  When every newly seen page belongs to one of these streams, reserve
  half the remaining pressure capacity or the larger ordinary stride
  cost, whichever is greater, subject to the same cap. A write stream
  or a varying stride can still consume the entire allowance.

A matched assembly pair cycles through identical reads. For 1,572,879
instructions, preserving the index and writing it back via a conditional
move now give the same long-load counter of 24,964 with an 8 MiB table.
Both give zero on 4 KiB. The latter loop previously gave zero even on
the larger table. Live clock publication preserves the counters.

## Which results are independent?

The [box filter](SCREENS.md) and [ticket lookup](TICKETS.md) helped
identify the two missing effects. Both are now development evidence.
We fixed the client before measuring [event stream merges](MERGES.md)
and [empty rectangles](PLOTS.md). Each contributes six inputs, two
algorithms and two compilers. A comparison uses the first reading
on each CPU. Repetitions only measure stability.

## First measurements on new programs

Of 48 [worker](TRIAL_LIMITS.md) cases, just five first estimates
were within a factor of 1.30 of both native references. Of 24
algorithm pairs, six relative speeds met the same bound. The
two pairs with a 1.25× gap on both CPUs were **both reversed**.
The paired v15 control gave the same totals. For the separate
[direct launches](TRIAL_CLOCK.md) the candidate got 12/48 times
and 5/24 speed ratios within the bound, and 5 of the 19 method
orders where both CPUs agreed.

Four later votes agreed on 376 of 384 limits. The two first native
votes matched 373 and 376. Each candidate schedule matched 372,
missing one timeout and adding three. No unanimous limit separated
the two methods. Counting just the decisions hides the poor
method rankings on these programs.

## Earlier programs

On [480 cases](CANDIDATES.md), Address matched 221 of 234
stable orders, all 65 twofold and 17 of 24 fourfold slowdowns.
Both passes recovered 125/151 sole winners. The two missed Milan
timeouts in the earlier study remained. Instrumentation used
7.04% more CPU time on the 480 cases and 7.01% more on the 654
historical cases compared with its paired control.

## Combined panel after adding the two problems

Across 75 studies, 1,880 of 3,220 direct cases had identical
estimates on all four launches. The maximum stayed within 1% of
the minimum in 3,151 cases and within 5% in all cases.
Instrumentation used 1,134.29 CPU seconds against 1,065.25 for
its paired control (+6.48%). This includes the two new problems.

For the 47 programs with worker votes, the comparison covers
1,468 cases, 70,464 native launches and 5,872 readings from the
installed meter. These are separate from the candidate launches.

* On the first candidate schedule, 526/1,468 estimates and 446/734
  method speed ratios were within 1.30× of both CPU references.
  Of 399 orders with a 25% gap on both CPUs, 393 were correct.
* With a stricter requirement of disjoint ranges over all four later
  native times, the candidate preserved 451/478 orders. Requiring
  the same 25% gap between the ranges gave 302/303.
* The two schedules agreed with 10,926 and 10,927 of 11,370
  unanimous decisions. They missed 417 and 416 timeouts respectively
  and added 27 each. Both identified 244/357 sole winners. The
  installed meter identified 158/357 and matched 10,728 decisions
  in either schedule. Four candidate decisions changed across
  repeated readings.

Only the [48 new cases](#first-measurements-on-new-programs) measure
transfer to unseen programs here. These totals also include
programs used to develop the meter.
