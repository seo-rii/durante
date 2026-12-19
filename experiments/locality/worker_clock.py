"""Common worker clock for a validated v15 report. No fitting on the live path."""
from typing import NamedTuple

PPM = 1_000_000


def estimate(ns, limit_ms):
    result = dict(estimated_cpu_ns=ns, estimated_cpu_ms_ceil=(ns + 999_999) // 1_000_000)
    if limit_ms is not None:
        result["simulated_over_limit"] = ns > limit_ms * 1_000_000
    return result


def contributions(work, prices):
    instructions = work["instructions"] * prices["instructions"]
    # Only the original pressure receives the adjustment. Sampled load
    # delay already has a separate contribution to the raw estimate.
    pressure = (work["pressure_x128"] * prices["pressure_x128"]
                + work["excess_x4"] * prices["excess_x4"])
    blocks = work["blocks"]
    branch = pressure * work["branch_pairs"] // blocks if blocks else 0
    return instructions, pressure, branch


class Clock(NamedTuple):
    rate_ppm: int
    offset_ns: int
    instruction_ppm: int
    pressure_ppm: int
    branch_delta_ppm: int

    def __call__(self, raw_ns, work, frozen):
        return self.project(raw_ns, *contributions(work, frozen["prices"]), ticks=frozen["ticks_per_ns"])

    def project(self, raw_ns, instructions, pressure, branch, *, ticks):
        amount = ((self.rate_ppm * raw_ns + self.offset_ns * PPM) * ticks
                  + self.instruction_ppm * instructions + self.pressure_ppm * pressure
                  + self.branch_delta_ppm * branch)
        unit = PPM * ticks
        return (amount + unit - 1) // unit


# Reproduced offline by trial_projection on the original 55 problems.
WORKER = Clock(1_154_404, 508_804, 812_508, 130_631, -454_819)
