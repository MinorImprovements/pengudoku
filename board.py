#!/usr/bin/env python3
"""Reads a Pengudoku board off a screenshot, and solves it.

The game is the Queens puzzle with penguins. It states its own rules on screen:

    1 Penguin Per Color
    1 Penguin Per Column And Row
    Penguins Cannot Touch

so an N x N board carries N colour regions and takes N penguins, no two of them sharing a row or
a column and no two of them orthogonally or diagonally adjacent.

Nothing here assumes a size. The grid's dimensions, its position and its pitch are all measured
from the pixels, because the game grows the board as the levels go on and a reader that knows
"five by five" is a reader with a shelf life.

Geometry comes from the pixels and the colours come from a lattice built on that geometry - not
the other way round. A cell with a penguin on it is a cell whose middle is a cartoon bird, so its
blob is broken and its colour is unreadable in the centre; finding the grid first and then asking
each lattice point what colour it is around the edges is what survives that.
"""

from __future__ import annotations

# The page background behind the board, and the board's own white tray. Neither is a cell.
BACKGROUND = (178, 235, 247)
TRAY = (255, 255, 255)
NEAR = 26

# A cell is a rounded square of flat colour. These bound what counts as one, as a fraction of
# the screen width, so the same numbers work on a different handset.
CELL_MIN_FRAC = 0.05
CELL_MAX_FRAC = 0.32
# How square. The rounded corners cost a little, so this is not tight.
CELL_SQUARENESS = 0.22
# How much of its own bounding box a cell must fill. A cell is a solid block; the penguin art and
# the rule diagrams up the top are not.
CELL_SOLID = 0.70

# Sampling step for blob detection. Four is plenty at this scale and keeps the scan quick.
STEP = 4

# Cells must agree on size to within this fraction to be taken for the same grid. Tightened from
# 0.25: the little diagrams on the rules banner are 58px squares, which against a 74px cell on a
# ten-by-ten board slipped inside the looser figure and put a stray column into the lattice.
SIZE_AGREEMENT = 0.16
# How close two cell centres must be, as a fraction of a cell's side, to be the same row or
# column. Tighter than it first was: the undo button sits 50px from the board's left column and
# a looser figure merged the two.
LATTICE_TOLERANCE = 0.25
# How far a gap between neighbouring rows may stray from the pitch and still count as one step.
PITCH_TOLERANCE = 0.3
# The smallest grid worth believing in.
MIN_GRID = 3


def _near(p, want, slack: int = NEAR) -> bool:
    return all(abs(p[i] - want[i]) <= slack for i in range(3))


def _is_cell_colour(p) -> bool:
    """Whether a pixel could belong to a cell: coloured, and not the page or the tray."""
    r, g, b = p[0], p[1], p[2]
    if _near(p, BACKGROUND) or _near(p, TRAY):
        return False
    # Cells are pastel but definitely coloured; the tray and the page are not.
    return max(r, g, b) - min(r, g, b) > 18 and max(r, g, b) > 90


def blobs(im, keep, min_points: int = 40):
    """Connected runs of pixels that `keep` accepts, as (x0, x1, y0, y1, count)."""
    w, h = im.size
    px = im.load()
    seen: set[tuple[int, int]] = set()
    out = []
    for y in range(0, h, STEP):
        for x in range(0, w, STEP):
            if (x, y) in seen or not keep(px[x, y]):
                continue
            stack = [(x, y)]
            seen.add((x, y))
            pts = []
            while stack:
                cx, cy = stack.pop()
                pts.append((cx, cy))
                for dx, dy in ((STEP, 0), (-STEP, 0), (0, STEP), (0, -STEP)):
                    q = (cx + dx, cy + dy)
                    if q in seen or not (0 <= q[0] < w and 0 <= q[1] < h):
                        continue
                    if keep(px[q[0], q[1]]):
                        seen.add(q)
                        stack.append(q)
            if len(pts) >= min_points:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                out.append((min(xs), max(xs), min(ys), max(ys), len(pts)))
    return out


def cell_blobs(im):
    """Every blob that looks like a board cell, before any grid is inferred."""
    w, h = im.size
    lo, hi = w * CELL_MIN_FRAC, w * CELL_MAX_FRAC
    out = []
    for x0, x1, y0, y1, n in blobs(im, _is_cell_colour):
        bw, bh = x1 - x0, y1 - y0
        if not (lo <= bw <= hi and lo <= bh <= hi):
            continue
        if abs(bw - bh) > CELL_SQUARENESS * max(bw, bh):
            continue
        cells = max(1, (bw // STEP + 1) * (bh // STEP + 1))
        if n / cells < CELL_SOLID:
            continue
        out.append((x0, x1, y0, y1))
    return out


def _cluster(values: list[int], tolerance: float) -> list[float]:
    """Groups near-equal coordinates and returns each group's mean, in order."""
    if not values:
        return []
    values = sorted(values)
    groups = [[values[0]]]
    for v in values[1:]:
        if v - groups[-1][-1] <= tolerance:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


def _evenly_spaced(centres: list[float]) -> list[float]:
    """The largest set of centres that sit on one evenly pitched lattice.

    This is what keeps the chrome out of the board. The undo and pause buttons are rounded
    squares of flat colour measuring 136x144 - the same size as a cell on a six-by-six board - so
    they pass every test about shape and size and quietly added a seventh row 656 pixels above
    the real first one. What they cannot fake is standing a whole pitch from the rest of the grid.

    Written as a lattice fit rather than as "the longest unbroken run", which is what it was
    first and was not enough. On a ten-by-ten board a stray column centre at 608 landed between
    the real 586 and 679; a run-based version stopped dead at the intruder and reported six
    columns for a ten-column board, so a genuine board was thrown away. Fitting a progression
    instead lets the lattice step straight over an interloper, and keeping only the nearest
    candidate for each step is what decides between 586 and 608 for the same slot.
    """
    if len(centres) < 3:
        return centres
    gaps = sorted(centres[i + 1] - centres[i] for i in range(len(centres) - 1))
    pitch = gaps[len(gaps) // 2]
    if pitch <= 0:
        return centres
    tol = PITCH_TOLERANCE * pitch
    best: list[float] = []
    for start in centres:
        # Every centre that falls on this progression, keeping the closest for each step.
        slots: dict[int, float] = {}
        for c in centres:
            k = round((c - start) / pitch)
            want = start + k * pitch
            if abs(c - want) > tol:
                continue
            if k not in slots or abs(c - want) < abs(slots[k] - want):
                slots[k] = c
        # And the longest unbroken stretch of steps within it, so two separate grids on one
        # screen cannot be welded into a single oversized one.
        ks = sorted(slots)
        run: list[int] = []
        cur = [ks[0]]
        for a, b in zip(ks, ks[1:]):
            if b == a + 1:
                cur.append(b)
            else:
                if len(cur) > len(run):
                    run = cur
                cur = [b]
        if len(cur) > len(run):
            run = cur
        got = [slots[k] for k in run]
        if len(got) > len(best):
            best = got
    return best


def lattice(im):
    """The grid, as (column centres, row centres, pitch), or None.

    The cells that agree on size are what define it. A stray blob of the right shape - one of the
    little rule diagrams at the top of the screen is a grid of tiny squares, which is exactly the
    thing to be fooled by - will not match the board's cell size, and the board is the largest
    group that does agree.
    """
    found = cell_blobs(im)
    if len(found) < MIN_GRID * MIN_GRID - 2:
        return None

    # Group by size, then keep the largest group. Measured on side length rather than area so a
    # near-square blob and a true square land together.
    sides = sorted(((x1 - x0) + (y1 - y0)) / 2 for x0, x1, y0, y1 in found)
    best: list = []
    for s in sides:
        group = [
            b for b in found
            if abs(((b[1] - b[0]) + (b[3] - b[2])) / 2 - s) <= SIZE_AGREEMENT * s
        ]
        if len(group) > len(best):
            best = group
    if len(best) < MIN_GRID * MIN_GRID - 2:
        return None

    side = sum(((b[1] - b[0]) + (b[3] - b[2])) / 2 for b in best) / len(best)
    tol = side * LATTICE_TOLERANCE
    cols = _evenly_spaced(_cluster([(b[0] + b[1]) // 2 for b in best], tol))
    rows = _evenly_spaced(_cluster([(b[2] + b[3]) // 2 for b in best], tol))
    if len(cols) < MIN_GRID or len(rows) < MIN_GRID:
        return None

    # Re-measure from only the blobs that lie on the surviving grid, so a discarded outlier
    # cannot still be shifting a row or column centre it was merged into.
    on_grid = [
        b for b in best
        if any(abs((b[0] + b[1]) / 2 - c) <= tol for c in cols)
        and any(abs((b[2] + b[3]) / 2 - r) <= tol for r in rows)
    ]
    if len(on_grid) >= MIN_GRID * MIN_GRID - 2:
        cols = _evenly_spaced(_cluster([(b[0] + b[1]) // 2 for b in on_grid], tol))
        rows = _evenly_spaced(_cluster([(b[2] + b[3]) // 2 for b in on_grid], tol))
    if len(cols) < MIN_GRID or len(rows) < MIN_GRID:
        return None
    return cols, rows, side


def cell_colour(im, cx: float, cy: float, side: float):
    """A cell's region colour, read away from its middle.

    The middle is where the penguin sits, and where the X of an excluded cell sits. Sampling a
    ring at roughly two thirds of the way out gets the flat colour in every case - a cell with a
    bird on it reads the same as its empty neighbours, which is the entire point.
    """
    import math
    from collections import Counter

    px = im.load()
    w, h = im.size
    counts: Counter = Counter()
    r = side * 0.36
    for deg in range(0, 360, 10):
        x = int(cx + r * math.cos(math.radians(deg)))
        y = int(cy + r * math.sin(math.radians(deg)))
        if 0 <= x < w and 0 <= y < h:
            p = px[x, y]
            if _is_cell_colour(p):
                counts[(p[0] // 12 * 12, p[1] // 12 * 12, p[2] // 12 * 12)] += 1
    if not counts:
        return None
    return counts.most_common(1)[0][0]


def has_penguin(im, cx: float, cy: float, side: float) -> bool:
    """Whether a penguin is standing on this cell.

    The bird is the only thing on the board with both near-black and near-white in it, and it
    covers the middle, so a small central patch settles it. An excluded cell carries a pale cross
    which has the white but none of the black.
    """
    px = im.load()
    w, h = im.size
    r = int(side * 0.22)
    dark = light = seen = 0
    for x in range(int(cx) - r, int(cx) + r + 1, 2):
        for y in range(int(cy) - r, int(cy) + r + 1, 2):
            if not (0 <= x < w and 0 <= y < h):
                continue
            p = px[x, y]
            seen += 1
            if max(p) < 90:
                dark += 1
            elif min(p) > 225:
                light += 1
    if not seen:
        return False
    return dark / seen > 0.06 and light / seen > 0.06


class Board:
    """A board read off the screen: its regions, its penguins, and where to tap."""

    def __init__(self, rows: int, cols: int, regions, penguins, centres, side: float) -> None:
        self.rows = rows
        self.cols = cols
        self.regions = regions      # regions[r][c] -> region id, or None if unreadable
        self.penguins = penguins    # set of (r, c) already placed
        self.centres = centres      # centres[(r, c)] -> (x, y) to tap
        self.side = side

    @property
    def region_count(self) -> int:
        return len({v for row in self.regions for v in row if v is not None})

    def unreadable(self) -> list[tuple[int, int]]:
        return [
            (r, c) for r in range(self.rows) for c in range(self.cols)
            if self.regions[r][c] is None
        ]

    def __str__(self) -> str:
        letters = "ABCDEFGHIJKLMNOP"
        out = []
        for r in range(self.rows):
            line = ""
            for c in range(self.cols):
                v = self.regions[r][c]
                ch = "?" if v is None else letters[v]
                line += ch.lower() if (r, c) in self.penguins else ch
            out.append(line)
        return "/".join(out)


def read_board(im):
    """The board on screen, or None if there is not one.

    Returning None rather than guessing matters more here than usual: the only safe tap in this
    game is the middle of a cell of a board that is definitely there, and an advertisement is
    exactly a screen where a board is not.
    """
    found = lattice(im)
    if found is None:
        return None
    cols, rows, side = found

    # A board is square. It has to be: one penguin per row and one per column, with as many
    # colours as rows, only works when the two counts agree, and every board seen from 4x4 to
    # 9x9 is square. So a lattice that is not square is a misreading, and saying so is better
    # than playing it - a run ended with the reader insisting on a "4x3 board, 3 cells
    # unreadable" and waiting for it to become legible, which it never would.
    if len(rows) != len(cols):
        return None

    # Colours first, then grouped into regions. Grouping is by distance rather than by equality,
    # because the same region shades very slightly differently across the board.
    raw = {}
    for ri, cy in enumerate(rows):
        for ci, cx in enumerate(cols):
            raw[(ri, ci)] = cell_colour(im, cx, cy, side)

    palette: list[tuple[int, int, int]] = []
    ids: dict[tuple[int, int], int | None] = {}
    for key, colour in raw.items():
        if colour is None:
            ids[key] = None
            continue
        for i, known in enumerate(palette):
            if sum(abs(colour[j] - known[j]) for j in range(3)) <= 40:
                ids[key] = i
                break
        else:
            palette.append(colour)
            ids[key] = len(palette) - 1

    regions = [[ids[(r, c)] for c in range(len(cols))] for r in range(len(rows))]
    centres = {
        (r, c): (int(cols[c]), int(rows[r]))
        for r in range(len(rows)) for c in range(len(cols))
    }
    penguins = {
        (r, c) for (r, c), (x, y) in centres.items() if has_penguin(im, x, y, side)
    }
    return Board(len(rows), len(cols), regions, penguins, centres, side)


# ---------------------------------------------------------------- solving


def solve(board: Board, touching_allowed: bool = False):
    """Where the penguins go, as a list of (row, col), or None if there is no answer.

    One per region, one per row, one per column, and none of them touching - including
    diagonally, which the game spells out as "Penguins Cannot Touch" and which is the rule that
    makes these boards interesting rather than trivial.

    Regions are tried in order of how few cells they have, which is the whole of the search
    strategy and is enough: these boards are small, and the fewest-options-first ordering means
    the answer falls out without any cleverness.
    """
    by_region: dict[int, list[tuple[int, int]]] = {}
    for r in range(board.rows):
        for c in range(board.cols):
            v = board.regions[r][c]
            if v is not None:
                by_region.setdefault(v, []).append((r, c))
    if not by_region:
        return None

    # Penguins already on the board are givens, not suggestions. The search has to build around
    # them rather than find its own answer and hope it agrees - it did agree on the first two
    # boards, which is exactly the kind of luck that hides a bug until it matters.
    placed: list[tuple[int, int]] = []
    used_rows: set[int] = set()
    used_cols: set[int] = set()
    settled: set[int] = set()
    for r, c in sorted(board.penguins):
        region = board.regions[r][c]
        if region is None:
            return None  # a penguin on a cell whose colour could not be read
        if region in settled or r in used_rows or c in used_cols:
            return None  # the board already breaks its own rules; do not touch it
        settled.add(region)
        placed.append((r, c))
        used_rows.add(r)
        used_cols.add(c)

    order = sorted(
        (k for k in by_region if k not in settled), key=lambda k: len(by_region[k])
    )

    def touches(r: int, c: int) -> bool:
        return any(abs(r - pr) <= 1 and abs(c - pc) <= 1 for pr, pc in placed)

    def search(i: int) -> bool:
        if i == len(order):
            return True
        for r, c in by_region[order[i]]:
            if r in used_rows or c in used_cols:
                continue
            if not touching_allowed and touches(r, c):
                continue
            placed.append((r, c))
            used_rows.add(r)
            used_cols.add(c)
            if search(i + 1):
                return True
            placed.pop()
            used_rows.discard(r)
            used_cols.discard(c)
        return False

    if not search(0):
        return None
    return sorted(placed)
