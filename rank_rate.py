#!/usr/bin/env python3
"""What a level is worth, and when that changes.

    python3 -I rank_rate.py /tmp/run.log              # the rate, in blocks, and a summary
    python3 -I rank_rate.py /tmp/run.log --per-level   # every level that earned something or not

This exists because the rate is not constant and the game says nothing about it: one stretch
filled the rank bar at 0.9 points a level, and the next sixty levels managed 0.08 each. Both
figures were measured by hand across several sessions, which is no way to watch something that
moves.

It reads the driver's log rather than its frames, which is the whole trick. A level has to be
*counted* before a gain can be divided by it, and only the driver's loop knows how many levels
it has placed - a finished level is a tap that the game accepted, not anything visible in a
screenshot afterwards. Counting win sheets in the frames was tried first and undercounted by
three to one, because a frame is kept per pass and most passes are not win sheets.

So play.py logs every reading of the bar with the level count and the clock beside it, and this
walks the pair of them:

    bar 91.75% after 37 level(s) at 10:14:02

Between two readings some number of levels were placed and the bar moved by some amount.

**Read the blocks, not the individual levels.** A single level's figure is not reliable, and the
measurements say so themselves: attributed one at a time the gains come out quantised at roughly
0.27%, 1.29% and 3.35%, the 0.27% being about one pixel of a 550-pixel bar - and they alternate,
a nothing followed by a double. Board size does not explain the spread (every size from 6x6 to
10x10 shows all three values), which leaves the obvious explanation: the game credits the bar a
beat after the level ends, so a reading can miss an award that the next one then collects. The
level count is exact; which side of a reading its award falls on is not.

Summed over ten levels that lag cancels, so the block table is the honest view and is what the
per-level listing is there to let you audit rather than to be quoted.
"""

from __future__ import annotations

import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import play as PL  # noqa: E402

READING = re.compile(
    r"^\s*bar\s+([0-9.]+)%\s+after\s+(\d+)\s+level\(s\)\s+at\s+(\d+):(\d+):(\d+)"
)
# A fall this large is the bar starting again on a new rank, not a level that lost ground.
WRAP_DROP = PL.RANK_WRAP_DROP


def parse(log_path: str):
    """(fill, levels placed, seconds into the log) for every logged reading."""
    out = []
    base = None
    for line in open(log_path):
        m = READING.match(line)
        if not m:
            continue
        fill = float(m.group(1)) / 100.0
        placed = int(m.group(2))
        clock = int(m.group(3)) * 3600 + int(m.group(4)) * 60 + int(m.group(5))
        if base is None:
            base = clock
        if clock < base:          # past midnight
            clock += 24 * 3600
        out.append((fill, placed, clock - base))
    return out


def steps(log_path: str):
    """(levels in this step, gain, fill after, seconds, promoted) between consecutive readings."""
    rows = parse(log_path)
    out = []
    for (f0, p0, _t0), (f1, p1, t1) in zip(rows, rows[1:]):
        gain = f1 - f0
        promoted = gain < -WRAP_DROP
        if promoted:
            gain += 1.0           # the bar wrapped: a rank finished inside this step
        out.append((p1 - p0, gain, f1, t1, promoted))
    return out


def earned(log_path: str):
    """(levels placed, bar earned in total, seconds) at every reading.

    Cumulative, so a block's rate can be taken as the bar earned across it divided by the levels
    placed across it. That is the figure to quote. Averaging the individual levels instead is
    biased: the award lands a beat late, so some steps show nothing and the next shows double,
    and which steps happen to hold exactly one level is not independent of that. On one stretch
    the two methods disagreed by a factor of two - 0.30% a level against 0.155% - and the
    cumulative one is the one that has to be right, because it is just the bar's own arithmetic.
    """
    rows = parse(log_path)
    out = []
    total = 0.0
    previous = None
    for fill, placed, secs in rows:
        if previous is not None:
            gain = fill - previous
            if gain < -WRAP_DROP:
                gain += 1.0
            total += gain
        previous = fill
        out.append((placed, total, secs))
    return out


def report(log_path: str, show_each: bool) -> None:
    rows = steps(log_path)
    if not rows:
        print(f"{os.path.basename(log_path)}: no bar readings logged yet")
        return

    # Only steps covering exactly one level say what that level was worth.
    singles = [(gain, secs, fill) for n, gain, fill, secs, _ in rows if n == 1]
    placed = sum(n for n, *_ in rows)
    promotions = sum(1 for *_, promoted in rows if promoted)
    total = sum(gain for _, gain, *_ in rows)
    span = rows[-1][3] / 60 if rows[-1][3] else 0

    print(f"{os.path.basename(log_path)}: {placed} level(s) over {span:.0f} minutes, "
          f"{total:.1%} of bar earned, {promotions} promotion(s)")

    if not singles:
        print("  no step covered exactly one level, so nothing can be attributed yet")
        return

    if show_each:
        print(f"\n{'at':>8s} {'gain':>8s} {'bar':>8s}")
        for gain, secs, fill in singles:
            flag = "   <- nothing" if gain <= 0.0005 else ""
            print(f"{secs / 60:7.1f}m {gain:7.2%} {fill:7.1%}{flag}")

    gains = [g for g, _, _ in singles]
    # Not "levels that earned nothing" - a step this small is one pixel of bar, and the award it
    # was looking for usually turns up in the next reading. Counted as a lag, which is what it is.
    stalled = sum(1 for g in gains if g <= 0.005)
    print(f"\n{len(singles)} level(s) fell one to a reading")
    print(f"  mean {statistics.mean(gains):.2%} per level, "
          f"median {statistics.median(gains):.2%}, best {max(gains):.2%}")
    print(f"  readings that caught no award: {stalled} of {len(gains)} "
          f"({stalled / len(gains):.0%}) - collected by the next one")

    # The table to read: bar earned across a block of levels, over the levels in it.
    marks = earned(log_path)
    # Which levels actually paid. A level does not earn a little - it earns a lump or nothing,
    # so the rate is the lump times how often one lands, and both of those move.
    paid = {}
    rows_p = parse(log_path)
    for (f0, p0, _), (f1, p1, _t) in zip(rows_p, rows_p[1:]):
        if p1 - p0 != 1:
            continue
        gain = f1 - f0
        if gain < -WRAP_DROP:
            gain += 1.0
        paid[p1] = gain > 0.005

    block = 10
    print(f"\n{'levels':>11s} {'minutes':>9s} {'bar earned':>11s} {'per level':>10s} "
          f"{'paid':>9s}")
    start_levels = marks[0][0]
    edge = start_levels
    while True:
        lo = edge
        hi = lo + block
        at_lo = [m for m in marks if m[0] <= lo]
        at_hi = [m for m in marks if m[0] <= hi]
        if not at_lo or not at_hi:
            break
        a, b = at_lo[-1], at_hi[-1]
        levels = b[0] - a[0]
        if levels <= 0:
            break
        got = b[1] - a[1]
        seen = [paid[k] for k in range(a[0] + 1, b[0] + 1) if k in paid]
        share = f"{sum(seen)}/{len(seen)}" if seen else "-"
        print(f"{a[0] + 1:5d}-{b[0]:<5d} {a[2] / 60:4.0f}-{b[2] / 60:<4.0f} "
              f"{got:10.1%} {got / levels:9.2%} {share:>9s}")
        if b[0] >= marks[-1][0]:
            break
        edge = hi

    overall = marks[-1][1]
    span_levels = marks[-1][0] - start_levels
    if span_levels > 0:
        print(f"\n  overall {overall:.1%} of bar over {span_levels} level(s) "
              f"= {overall / span_levels:.2%} per level")


def main() -> int:
    args = list(sys.argv[1:])
    show_each = "--per-level" in args
    if show_each:
        args.remove("--per-level")
    if not args:
        print(__doc__)
        return 2
    for path in args:
        report(path, show_each)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
