#!/usr/bin/env python3
"""Measures the rank progress bar, and works out how much a level is worth.

    python3 -I progress.py <frame.png> ...        # the fill on each frame
    python3 -I progress.py --run /tmp/pr6 /tmp/pr6.log   # fill against levels placed

The bar is read geometrically rather than by reading the number printed on it. The fill is a
teal-to-blue gradient and the remainder is flat navy, so the fraction filled is just how much of
the bar's length is one and not the other - which needs no digit templates and is exact to about
a pixel, where the printed number is rounded to a whole percent.
"""

from __future__ import annotations

import os
import re
import sys

# Measured at y=205 across four frames: the fill runs (53,230,196) at its left end to
# (57,198,223) at its right, and the unfilled remainder is a flat (43,54,120).
BAR_Y_FRACTIONS = (0.0855, 0.0876)  # a couple of rows to try, as fractions of screen height


def _is_fill(p) -> bool:
    r, g, b = p[0], p[1], p[2]
    return r < 90 and g > 180 and b > 170


def _is_empty(p) -> bool:
    r, g, b = p[0], p[1], p[2]
    return r < 70 and g < 80 and 90 < b < 160


def rank_progress(im) -> float | None:
    """How full the rank bar is, from 0 to 1, or None if the bar is not on screen."""
    w, h = im.size
    px = im.load()
    best = None
    for frac in BAR_Y_FRACTIONS:
        y = int(h * frac)
        if not (0 <= y < h):
            continue
        kinds = []
        for x in range(0, w):
            p = px[x, y]
            if _is_fill(p):
                kinds.append((x, "f"))
            elif _is_empty(p):
                kinds.append((x, "e"))
        if len(kinds) < w * 0.2:
            continue
        # The bar is the one long span of fill-or-empty; take its extent and the share that is
        # filled. The white percentage text sits on top of it and belongs to neither, so it is
        # simply not counted.
        xs = [x for x, _ in kinds]
        x0, x1 = min(xs), max(xs)
        inside = [k for x, k in kinds if x0 <= x <= x1]
        filled = sum(1 for k in inside if k == "f")
        total = len(inside)
        if total:
            got = filled / total
            if best is None or total > best[1]:
                best = (got, total)
    return None if best is None else best[0]


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--run":
        from PIL import Image

        frames_dir, log_path = sys.argv[2], sys.argv[3]
        placed_by_pass = {}
        passes = 0
        placed = 0
        for line in open(log_path):
            if line.strip().startswith(("  ", "    ")) and "board," in line:
                pass
            if "== level" in line:
                placed += 1
            if line.startswith(("  ", "    ")):
                pass
            placed_by_pass[passes] = placed
        rows = []
        for name in sorted(os.listdir(frames_dir)):
            if not name.endswith(".png"):
                continue
            n = int(re.sub(r"\D", "", name) or 0)
            im = Image.open(os.path.join(frames_dir, name)).convert("RGB")
            got = rank_progress(im)
            if got is not None:
                rows.append((n, got))
        print(f"{'frame':>7s} {'fill':>8s}")
        for n, got in rows:
            print(f"{n:7d} {got:7.1%}")
        if len(rows) >= 2:
            print(f"\nfrom {rows[0][1]:.1%} to {rows[-1][1]:.1%} "
                  f"over {rows[-1][0] - rows[0][0]} passes")
        return 0

    from PIL import Image

    for path in sys.argv[1:]:
        im = Image.open(path).convert("RGB")
        got = rank_progress(im)
        label = "no bar" if got is None else f"{got:.1%}"
        print(f"{os.path.basename(path):40s} {label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
