# Does the frequency of branch changes help with longer runs?

## Decision fixed before timing the new problems

[One offline correction](change_pressure.py) takes the same ordinary
counters as the [public worker conversion](PROJECTION.md). It leaves
the installation and the native judge unchanged. The prediction
uses no problem or solver identity, language, input, deadline, measured
CPU time or earlier reports. There is no training step at inference.

Let B count sampled blocks, H branch pairs, C changes after subtracting
periodic changes, A address observations and R region insertions.
Let p be the existing price of a change in nanoseconds. Add the
integer floor of the following charge to the public estimate in ns.

```text
2 C p × min(1, 3 C / H)^4 × (R / (R + 64))^2 × A / B
```

The extra charge is zero when C or R is zero, including both cases
of a zero denominator. Use exact products until the final division.
The cap bounds the extra to twice the original change charge. The
fourth power concentrates it on frequent changes. The other terms
dampen the effect when few regions or addresses were observed.
This is a hypothesis about overlapping costs. The counters cannot
establish that a branch change and a memory access occurred together.

We tried multiple feature combinations and weights on 1,660 cases
from 55 historical problems. These cases informed model design.
Compare public and adjusted times for both installed v15r1 reports
and the final direct client. Recheck earlier transfer cases and
the XOR and decision tree studies separately. We already
knew their earlier results.

Use three new problems with two methods in both C++ and Rust on
six inputs each. Run the installed v15r1 worker, first with the
same limit grid from 2 to 256 ms and then with the ordinary
measurements on CPUs 0 and 2. The input registrations and request
hashes must precede the first capture. Preserve both predictions
on each CPU. Compare the first one on each CPU and count four-run
changes separately.

Report individual deadline decisions and whole submissions. Reserve
the first of three native votes on each CPU as a baseline. Use the
four later votes at each limit and the mean of the four later CPU
times at the largest limit. Check factor errors, same-language
method ratios and clear method orders. A clear pair needs a native
gap of at least 1.25× in the same direction on both CPUs. Report
mixed votes separately. Keep any selected stress limits outside
the independent test. Gains only on the development set are
insufficient to change the public worker clock.
