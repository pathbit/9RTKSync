#!/usr/bin/env python3
"""Solves the sizing formula with the measured and the chosen numbers.

Measured inputs -- a frozen snapshot, reproducible with the command below on
this machine, as long as Claude Code keeps the files of that period:

    python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z

CHOSEN inputs, not measured: `CONCURRENCY` and `SLACK`. There is no measurement
behind them -- they are values picked here to vary and show the formula's
sensitivity. This script is not a source for those two numbers; it is the place
where they were picked. Measure yours.
"""

import math

# --- measured: profile of ONE active agent session (cut of 2026-09-13T02:00Z) ---
PROFILES = {
    "median": {"rate_per_hour": 206, "billable_input": 3914, "output": 723, "total_input": 88442},
    "p90": {"rate_per_hour": 342, "billable_input": 7668, "output": 1351, "total_input": 205437},
}

# --- published: API cap per tier, Opus 5 / Sonnet 5 rows ---
# SOURCE: https://platform.claude.com/docs/en/api/rate-limits - read on 2026-09-12.
# Note that this is a PER MINUTE cap (RPM/ITPM/OTPM), not window capacity: on
# the API the question is whether the burst blows the per-minute limit, not how
# much fits in a reset period. Besides, the API ITPM ignores cache reads, which
# the meter of a Pro/Max subscription does not do -- that is why the two halves
# of this script use different units on purpose.
API_TIERS = {
    "Start": {"rpm": 1_000, "itpm": 2_000_000, "otpm": 400_000},
    "Build": {"rpm": 5_000, "itpm": 5_000_000, "otpm": 1_000_000},
    "Scale": {"rpm": 10_000, "itpm": 10_000_000, "otpm": 2_000_000},
}

TEAM_SIZES = [3, 12, 40]
# CHOSEN, not measured: there is no concurrency measurement behind these
# values. They are here to show the formula's sensitivity, and that is why there
# are three. Whoever cites this script as the source of `c` is citing a guess.
CONCURRENCY = [0.4, 0.6, 1.0]
# CHOSEN: operating slack, the operator's decision, not a measurement result.
SLACK = 0.30
# PUBLISHED: Anthropic's 5 h reset window.
# SOURCE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan
WINDOW_HOURS = 5


def burst_demand(team_size, concurrency, profile, slack=SLACK):
    """Demand per minute: it is the cap that blows first."""
    simultaneous = team_size * concurrency
    rpm = simultaneous * profile["rate_per_hour"] / 60 * (1 + slack)
    return simultaneous, rpm, rpm * profile["billable_input"], rpm * profile["output"]


def smallest_tier(rpm, itpm, otpm):
    for name, tier in API_TIERS.items():
        if rpm <= tier["rpm"] and itpm <= tier["itpm"] and otpm <= tier["otpm"]:
            return name
    return "above Scale"


print("### API PATH - published cap, solved numerically")
for label, profile in PROFILES.items():
    print(f"\nprofile {label}: R_h={profile['rate_per_hour']} req/h, "
          f"T_in={profile['billable_input']} tok/req, T_out={profile['output']} tok/req, "
          f"slack={SLACK:.0%}")
    print(f"{'devs':>5} {'c':>5} {'U_sim':>6} {'RPM':>7} {'ITPM':>10} {'OTPM':>9}  minimum tier")
    for size in TEAM_SIZES:
        for factor in CONCURRENCY:
            simultaneous, rpm, itpm, otpm = burst_demand(size, factor, profile)
            print(f"{size:>5} {factor:>5.1f} {simultaneous:>6.1f} {rpm:>7.0f} "
                  f"{itpm:>10,.0f} {otpm:>9,.0f}  {smallest_tier(rpm, itpm, otpm)}")

print("\n\n### SUBSCRIPTION PATH (9Router) - C_window is [TO MEASURE]")
print("The unit here is TOTAL TOKENS (cached input included): the subscription")
print("meter does not publish what it counts, and calibration in Settings > Usage")
print("can only be done against the total traffic.\n")
print("D_total = U_sim * R_h * (T_tot + T_out) * W_h * (1 + F)")
for label, profile in PROFILES.items():
    for size in TEAM_SIZES:
        factor = 0.6
        simultaneous = size * factor
        demand = (simultaneous * profile["rate_per_hour"]
                  * (profile["total_input"] + profile["output"])
                  * WINDOW_HOURS * (1 + SLACK))
        print(f"profile {label:>7} | {size:>2} devs | c=0.6 | U_sim={simultaneous:4.1f} | "
              f"W={WINDOW_HOURS}h | D = {demand:,.0f} tokens -> L = ceil(D / C_window)")

print("\n\n### burst headroom against ONE API license at the Start tier (1000 rpm)")
for size in TEAM_SIZES:
    _, rpm, _, _ = burst_demand(size, 0.6, PROFILES["median"])
    print(f"{size:>2} devs, c=0.6 -> required peak {rpm:6.0f} rpm; "
          f"Start covers {math.floor(1000 / rpm)}x the demand")
