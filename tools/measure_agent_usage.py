#!/usr/bin/env python3
"""Measures an agent's real consumption profile from the Claude Code history.

Reads ONLY the numeric `usage` fields, `message.id` and `timestamp`. No
conversation content is read, aggregated or printed.

A caveat that changes the result: a single API response is usually written as
SEVERAL `type: "assistant"` lines (text + each tool block), all with the same
`message.id` and the same `usage` object. Counting lines inflates requests and
tokens by ~2x. Here each `message.id` counts once, and the script itself prints
the lines/ids ratio so this factor never has to be claimed without measurement.

The history is a LIVING corpus: it grows with every session, so running without
a cutoff gives a different result every day. Use `--until` to freeze the
measurement at an instant and get a number reproducible bit for bit -- as long
as Claude Code keeps the files of that period on disk.

`--since` closes the other side of the window. The two together serve to
calibrate `C_window`: cut out the period of one workday, read the GRAND TOTAL
printed at the end and divide by the fraction consumed on the vendor's usage
screen.
"""

import argparse
import glob
import json
import os
import statistics
from datetime import datetime, timedelta, timezone

HISTORY_ROOT = os.path.expanduser("~/.claude/projects")
IDLE_GAP = timedelta(minutes=20)   # gap that ends an "active hour"
MIN_TURNS_PER_SESSION = 10         # a session that is too short says nothing about pace
MIN_ACTIVE_SECONDS = 300


def parse_cutoff(text):
    """Converts the ISO-8601 cutoff received on the command line.

    History records are read with a time zone (the timestamp's `Z` becomes
    `+00:00`), so the cutoff needs a time zone too: comparing a naive instant with a
    zone-aware one raises TypeError.
    """
    moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def read_session(path, until=None, since=None):
    """Returns the unique turns of a session file, ordered in time.

    Also returns how many LINES were accepted to get to those turns -- same
    population, same filters -- because the ratio between the two counts is what
    measures the duplication inflation.
    """
    turns = {}
    lines_kept = 0
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if '"usage"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except Exception:
                    continue
                if record.get("type") != "assistant":
                    continue
                message = record.get("message") or {}
                usage = message.get("usage") or {}
                if not isinstance(usage, dict):
                    continue
                fresh_input = usage.get("input_tokens") or 0
                cache_write = usage.get("cache_creation_input_tokens") or 0
                cache_read = usage.get("cache_read_input_tokens") or 0
                output = usage.get("output_tokens") or 0
                if fresh_input + cache_write + cache_read + output <= 0:
                    continue
                try:
                    when = datetime.fromisoformat(
                        str(record.get("timestamp")).replace("Z", "+00:00")
                    )
                except Exception:
                    continue
                # Cutoff: everything after the frozen instant is left out, so
                # the same command line returns the same number tomorrow.
                if until is not None and when > until:
                    continue
                if since is not None and when < since:
                    continue
                lines_kept += 1
                # Deduplication: one API response = one message.id, not one line.
                # Among the lines that repeat the id, the one with the largest count stays: the
                # first ones may carry a still partial `output_tokens`.
                message_id = message.get("id") or f"{path}:{when.isoformat()}"
                candidate = (when, fresh_input + cache_write, output, cache_read)
                previous = turns.get(message_id)
                if previous is None or sum(candidate[1:]) > sum(previous[1:]):
                    turns[message_id] = candidate
    except Exception:
        return [], 0
    return sorted(turns.values(), key=lambda t: t[0]), lines_kept


def active_seconds(turns):
    """Time the agent was actually sending requests, ignoring long pauses."""
    total = 0.0
    for previous, current in zip(turns, turns[1:]):
        delta = current[0] - previous[0]
        if timedelta(0) <= delta <= IDLE_GAP:
            total += delta.total_seconds()
    return total


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    index = int(round(fraction * (len(ordered) - 1)))
    return ordered[max(0, min(len(ordered) - 1, index))]


parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument(
    "--until",
    metavar="ISO8601",
    default=None,
    help="freezes the measurement: ignores everything timestamped after this instant. "
         "Needs a time zone, for example 2026-09-12T22:00:00Z. Without it the measurement "
         "scans the whole history and changes with every new session.",
)
parser.add_argument(
    "--since",
    metavar="ISO8601",
    default=None,
    help="lower bound of the window, same format as --until. With both, the "
         "measurement covers only the requested period -- the cut that calibrates C_window.",
)
args = parser.parse_args()
cutoff = parse_cutoff(args.until) if args.until else None
floor = parse_cutoff(args.since) if args.since else None

billable_input, output_tokens, cached_input, total_input = [], [], [], []
request_rates, session_spans = [], []
grand_billable = grand_output = grand_cached = grand_turns = grand_lines = 0

for session_path in glob.glob(os.path.join(HISTORY_ROOT, "**", "*.jsonl"), recursive=True):
    turns, lines_kept = read_session(session_path, cutoff, floor)
    if len(turns) < MIN_TURNS_PER_SESSION:
        continue
    elapsed = active_seconds(turns)
    if elapsed < MIN_ACTIVE_SECONDS:
        continue
    count = len(turns)
    billable_input.append(sum(t[1] for t in turns) / count)
    output_tokens.append(sum(t[2] for t in turns) / count)
    cached_input.append(sum(t[3] for t in turns) / count)
    total_input.append(sum(t[1] + t[3] for t in turns) / count)
    request_rates.append(count / (elapsed / 3600.0))
    session_spans.append((turns[0][0], turns[-1][0]))
    grand_billable += sum(t[1] for t in turns)
    grand_output += sum(t[2] for t in turns)
    grand_cached += sum(t[3] for t in turns)
    grand_turns += count
    grand_lines += lines_kept

print(f"window start (--since)                      : {args.since or 'none (from the beginning)'}")
print(f"window end (--until)                        : {args.until or 'none (living corpus)'}")
print(f"sessions analyzed                           : {len(request_rates)}")
print(f"assistant lines with usage (before dedup)   : {grand_lines}")
print(f"unique turns (dedup by message.id)          : {grand_turns}")
inflation = f"{grand_lines / grand_turns:.2f}x" if grand_turns else "n/a"
print(f"inflation from counting lines, not ids      : {inflation}")
print(f"T_in  input counted for ITPM     median     : {statistics.median(billable_input):.0f}")
print(f"T_in  input counted for ITPM     p90        : {percentile(billable_input, 0.90):.0f}")
print(f"T_out output                     median     : {statistics.median(output_tokens):.0f}")
print(f"T_out output                     p90        : {percentile(output_tokens, 0.90):.0f}")
print(f"T_cache cache read               median     : {statistics.median(cached_input):.0f}")
print(f"T_tot total input (counted+cache) median    : {statistics.median(total_input):.0f}")
print(f"T_tot total input (counted+cache) p90       : {percentile(total_input, 0.90):.0f}")
print(f"R_h   requests per active hour   median     : {statistics.median(request_rates):.0f}")
print(f"R_h   requests per active hour   p90        : {percentile(request_rates, 0.90):.0f}")
total_all = grand_billable + grand_output + grand_cached
print(f"cache read share of total                   : {grand_cached / total_all * 100:.1f}%")
print(f"total input / counted input ratio           : "
      f"{statistics.median(total_input) / statistics.median(billable_input):.1f}x")

# Concurrency: how many sessions overlap in time. On a single-operator machine
# this measures subagent parallelism, not team concurrency.
events = []
for start, end in session_spans:
    events.append((start, 1))
    events.append((end, -1))
events.sort()
open_sessions = peak = 0
for _, delta in events:
    open_sessions += delta
    peak = max(peak, open_sessions)
print(f"peak concurrent sessions                    : {peak}")

# Raw sum of the period -- this, not the median, is what calibrates C_window:
# cut out the workday with --since/--until, read the fraction p consumed on the
# vendor's usage screen and take C_window ~= GRAND TOTAL / p.
print()
print(f"GRAND TOTAL total input (counted+cache)     : {grand_billable + grand_cached}")
print(f"GRAND TOTAL output                          : {grand_output}")
print(f"GRAND TOTAL total tokens in the period      : "
      f"{grand_billable + grand_cached + grand_output}")
