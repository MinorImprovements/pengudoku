#!/usr/bin/env python3
"""Plays Pengudoku over adb: reads the board, solves it, places the penguins.

    python3 -I play.py 10            # play up to 10 levels
    python3 -I play.py 10 /tmp/frames   # and keep a frame of every board it reads

The game's own rules, stated on its rule banner, are in board.py. This file is about getting
them onto the phone without hurting anything, and most of it is about advertisements.

Why the advertisements get this much attention: tapping a cell during the tutorial threw an
interstitial which launched TikTok's account-signup flow and asked for a birthdate. A driver that
keeps tapping coordinates while that is on screen is typing into somebody else's signup form. So
the rule here is stronger than "avoid the ad button" - it is that **every tap must name the thing
it is aimed at**, and the only things with names are:

  * the middle of a cell of a board that has actually been found in the pixels,
  * a menu button that has actually been found in the pixels,
  * a close button that has actually been found in the pixels,
  * the Back key.

There is no fallback that taps a remembered coordinate, because a remembered coordinate is
exactly what becomes dangerous the moment the screen is not what it was.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board as B  # noqa: E402

GAME = "gg.dolly.pengudoku"
# The activity the game itself runs in. This matters more than it looks: the advertisements run
# *inside the game's own package* -
#
#   gg.dolly.pengudoku/com.fyber.inneractive.sdk.activities.InneractiveFullscreenAdActivity
#
# so a check on the package name alone reports the game as happily in front while a full-screen
# advert for something else is on the glass. Being a Unity game, the real thing runs in a
# UnityPlayerActivity and every advertisement SDK brings its own activity, which is what tells
# them apart.
GAME_ACTIVITY = "unityplayeractivity"


def _find_adb() -> str:
    """Where adb is, which is not necessarily on the PATH - see the Eatventure driver."""
    found = shutil.which("adb")
    if found:
        return found
    known = os.path.expanduser("~/android-sdk/platform-tools/adb")
    return known if os.path.exists(known) else "adb"


ADB = _find_adb()

# The menu's big button - PLAY on a fresh level, CONTINUE on a resumed one. Found by colour and
# by being much wider than tall, which is what separates it from the board's purple cells.
MENU_MIN_W = 240
MENU_ASPECT = 2.0
# How long to let the board's entrance animation finish. The cells scale up as they appear, and a
# frame caught mid-animation has cells of the wrong size, which the reader correctly refuses.
SETTLE = 2.5
# Between the two taps of a double-tap, and between placements.
DOUBLE_GAP = 0.08
PLACE_PAUSE = 0.45


def sh(*args: str, timeout: float = 40) -> str:
    out = subprocess.run([ADB, *args], capture_output=True, timeout=timeout, text=True)
    return out.stdout


def frame(keep: str | None = None):
    """The screen now, retrying once if the capture comes back truncated."""
    from PIL import Image

    for attempt in (1, 2):
        raw = subprocess.run(
            [ADB, "exec-out", "screencap", "-p"], capture_output=True, timeout=40
        ).stdout
        path = "/tmp/pengudoku-frame.png"
        with open(path, "wb") as f:
            f.write(raw)
        try:
            im = Image.open(path).convert("RGB")
        except Exception as exc:  # a truncated capture is worth one more go
            print(f"  capture {attempt} unreadable ({exc}); retrying", flush=True)
            time.sleep(1.0)
            continue
        if keep:
            im.save(keep)
        return im
    raise RuntimeError("could not read the screen twice in a row")


def foreground() -> str:
    for line in sh("shell", "dumpsys", "window").splitlines():
        if "mCurrentFocus" in line:
            return line.strip()
    return ""


def package_of(focus: str) -> str | None:
    """The package name out of a mCurrentFocus line, if there is one."""
    for token in focus.replace("}", " ").split():
        if "/" in token and "." in token:
            return token.split("/")[0]
    return None


def activity_of(focus: str) -> str | None:
    """The activity name out of a mCurrentFocus line, if there is one."""
    for token in focus.replace("}", " ").split():
        if "/" in token and "." in token:
            return token.split("/", 1)[1]
    return None


def playable(focus: str | None = None) -> bool:
    """Whether the game's own screen is in front - not an advert wearing its package name."""
    focus = foreground() if focus is None else focus
    if package_of(focus) != GAME:
        return False
    act = activity_of(focus) or ""
    return GAME_ACTIVITY in act.lower()


def back() -> None:
    sh("shell", "input", "keyevent", "KEYCODE_BACK")


def tap(x: int, y: int, why: str) -> None:
    print(f"    tap ({x},{y}) - {why}", flush=True)
    sh("shell", "input", "tap", str(x), str(y))


def double_tap(x: int, y: int, why: str) -> None:
    """Two taps in one shell call, because the game wants a double-tap to place a penguin.

    One call rather than two, since two round trips through adb are far enough apart that the
    game reads them as two separate taps - which is the gesture for excluding a cell, twice, and
    leaves the board marked up instead of played.
    """
    print(f"    double-tap ({x},{y}) - {why}", flush=True)
    sh("shell", f"input tap {x} {y}; input tap {x} {y}")


# ---------------------------------------------------------------- advertisements


def ensure_game(tries: int = 4) -> bool:
    """Gets the game back in front, and refuses to do anything else until it is.

    Back first, because that is what dismisses an interstitial and what backs out of whatever an
    interstitial has launched. If Back will not do it - TikTok's signup took two presses and then
    sat on its splash screen - the intruder is stopped outright and the game relaunched. Stopping
    another app is heavy-handed, and it is still the gentlest thing that reliably works: the
    alternative is a driver tapping coordinates into a stranger's form.
    """
    for attempt in range(1, tries + 1):
        focus = foreground()
        if GAME in focus:
            return True
        who = package_of(focus) or "something"
        print(f"  {who} is in front, not the game (attempt {attempt})", flush=True)
        if attempt < tries:
            back()
            time.sleep(2.0)
            continue
        if who and who != GAME and "." in who:
            print(f"  stopping {who} and relaunching the game", flush=True)
            sh("shell", "am", "force-stop", who)
        sh(
            "shell", "monkey", "-p", GAME,
            "-c", "android.intent.category.LAUNCHER", "1",
        )
        time.sleep(5.0)
    return GAME in foreground()


# Where the rank badge sits: a cyan-to-blue rounded square in the top left with the rank
# number on it in white. The band is generous, and the word RANK above it is excluded by
# starting below it - those letters are white blobs too, at y=154 against the digit's y=194.
RANK_BAND = (0.26, 0.44, 0.068, 0.108)
RANK_GRID = 8


def rank_shape(im):
    """The rank number as a coarse bitmap, or None if the badge is not on screen.

    Deliberately not read as a number. Recognising digits would need templates, and a template
    for the rank being waited for is the one thing not available in advance - you cannot
    photograph rank four before reaching it. What *is* known is that the rank only ever goes up,
    one at a time, so counting the number of times this shape changes is enough to know the rank
    from a starting point read once by eye.
    """
    w, h = im.size
    x0, x1 = w * RANK_BAND[0], w * RANK_BAND[1]
    y0, y1 = h * RANK_BAND[2], h * RANK_BAND[3]
    parts = []
    for bx0, bx1, by0, by1, _n in B.blobs(im, lambda p: min(p) > 225, min_points=6):
        cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            parts.append((bx0, bx1, by0, by1))
    if not parts:
        return None
    # One bounding box over every digit, so a two-figure rank reads as one shape.
    gx0 = min(p[0] for p in parts)
    gx1 = max(p[1] for p in parts)
    gy0 = min(p[2] for p in parts)
    gy1 = max(p[3] for p in parts)
    if gx1 - gx0 < 8 or gy1 - gy0 < 8:
        return None
    px = im.load()
    # And it has to be standing on the badge. Without this the level title does the job instead:
    # in a level the header reads "LVL12" in big white letters, and its L and V fall inside the
    # band, so two frames of one level were counted as two rank-ups while the rank sat at 2 the
    # whole time. The badge is a saturated cyan-to-blue chip - measured (50,200,217) at the top
    # and (44,145,246) at the bottom - and the title sits on the pale page instead, at
    # (178,235,247).
    ring = []
    for x in (gx0 - 12, gx1 + 12):
        for frac in (0.2, 0.5, 0.8):
            y = int(gy0 + (gy1 - gy0) * frac)
            if 0 <= x < w and 0 <= y < h:
                ring.append(px[int(x), y])
    if not ring:
        return None
    on_badge = sum(1 for p in ring if p[2] > 190 and p[0] < 120) / len(ring)
    if on_badge < 0.6:
        return None
    bits = []
    for row in range(RANK_GRID):
        for col in range(RANK_GRID):
            x = int(gx0 + (gx1 - gx0) * (col + 0.5) / RANK_GRID)
            y = int(gy0 + (gy1 - gy0) * (row + 0.5) / RANK_GRID)
            bits.append(1 if min(px[x, y]) > 225 else 0)
    return tuple(bits)


# A dialog's white sheet. Size will not do, because the board sits on a white tray that is
# *larger* than the dialog - 960x956 against 688x704 - so what separates them is how filled in
# they are. Measured: the YOU WIN sheet is 0.51 solid white, the board trays 0.19 to 0.24, and
# the home menu's panel 0.29, which is why the floor sits between them.
DIALOG_MIN_W = 300
DIALOG_MIN_H = 250
DIALOG_SOLID = 0.40


def dialog_panel(im):
    """A dialog covering the board, as (x0, x1, y0, y1), or None.

    Needed because a finished level puts a YOU WIN sheet over the board and leaves the board
    showing around its edges. The reader duly found the exposed cells, built a four-by-four
    lattice out of them and then waited forever for four cells it could not see to become
    legible - the run stopped there having played one level.

    So a dialog is checked for before a board is read: whatever is behind one is not a board to
    be played, it is a board to be left alone.
    """
    best = None
    for x0, x1, y0, y1, n in B.blobs(im, lambda p: min(p) > 235, min_points=200):
        bw, bh = x1 - x0, y1 - y0
        if bw < DIALOG_MIN_W or bh < DIALOG_MIN_H:
            continue
        cells = max(1, (bw // B.STEP + 1) * (bh // B.STEP + 1))
        if n / cells < DIALOG_SOLID:
            continue
        if best is None or bw * bh > (best[1] - best[0]) * (best[3] - best[2]):
            best = (x0, x1, y0, y1)
    return best


def menu_button(im):
    """The menu's PLAY or CONTINUE button, by colour and by being wide."""
    def purple(p):
        r, g, b = p[0], p[1], p[2]
        return 120 < r < 215 and 80 < g < 170 and b > 200 and b - g > 50

    best = None
    for x0, x1, y0, y1, _n in B.blobs(im, purple, min_points=100):
        bw, bh = x1 - x0, y1 - y0
        if bw < MENU_MIN_W or bh <= 0 or bw / bh < MENU_ASPECT:
            continue
        if best is None or bw * bh > best[2]:
            best = ((x0 + x1) // 2, (y0 + y1) // 2, bw * bh)
    return (best[0], best[1]) if best else None


CLOSE_MIN_SIDE = 18
CLOSE_MAX_SIDE = 70
# How dark the chip behind the cross must be.
CLOSE_SURROUND_DARK = 110
# How much of the button's middle is the white cross. The cross is thin, so this is low; the
# measured X on the Lords Mobile interstitial carries 0.29 of white in its middle.
CLOSE_WHITE_FLOOR = 0.10
# Where a way out is allowed to be, as fractions of the screen. Either top corner, because the
# playable adverts put their dismiss arrow on the left: the Lords Mobile interstitial's X is at
# (1016,153) and the Raid: Shadow Legends playable's arrow is at (94,178). Nothing in the middle,
# where the advert's own buttons are - SELECT, Install, Open App.
CLOSE_RIGHT_X = 0.60
CLOSE_LEFT_X = 0.25
CLOSE_MAX_Y = 0.30


def close_button(im):
    """The X that shuts an advertisement, whatever colour it has been painted.

    The first version of this looked for a red square, borrowed from the Eatventure driver. The
    advertisement that actually turned up has a *near-black* X - measured (33,31,20) with a white
    cross on it - so the colour was the wrong thing to key on. What every one of these has in
    common is the shape and the place: a small square in the top right-hand corner with a white
    cross in the middle of it.

    So the test is dark-or-red, square, small, top right, white in the middle. Deliberately
    narrow on position, because a false positive here means tapping an unidentified coordinate on
    somebody's advert, and the one thing on this screen that must never be pressed is the
    "Open App" button at the bottom.
    """
    px = im.load()
    w, h = im.size
    best = None
    for x0, x1, y0, y1, _n in B.blobs(im, lambda p: min(p) > 215, min_points=8):
        bw, bh = x1 - x0, y1 - y0
        if not (CLOSE_MIN_SIDE <= bw <= CLOSE_MAX_SIDE):
            continue
        if not (CLOSE_MIN_SIDE <= bh <= CLOSE_MAX_SIDE):
            continue
        if abs(bw - bh) > 0.35 * max(bw, bh):
            continue
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        if cy > h * CLOSE_MAX_Y:
            continue
        if not (cx > w * CLOSE_RIGHT_X or cx < w * CLOSE_LEFT_X):
            continue
        # The cross sits on a dark chip. This is what separates it from the game's own pause
        # button, which is also a small white glyph in the top right - but on pale blue.
        ring = []
        for dx in range(-bw, bw + 1, 4):
            for dy in (-bh - 6, bh + 6):
                x, y = cx + dx, cy + dy
                if 0 <= x < w and 0 <= y < h:
                    ring.append(px[x, y])
        if not ring:
            continue
        if sum(1 for p in ring if max(p) < CLOSE_SURROUND_DARK) / len(ring) < 0.6:
            continue
        if best is None or cy < best[1]:
            best = (cx, cy)
    return best


# ---------------------------------------------------------------- playing


def place_all(bd, solution) -> int:
    """Double-taps every cell of the solution not already holding a penguin.

    The screen is re-checked before every single tap, not once at the start. The advertisements
    here are on a timer rather than tied to finishing a board, so one can arrive between the
    second and third penguin of a four-penguin answer - and the taps that followed would land on
    whatever the advert put in that spot.

    Giving up half-way through is safe and needs no repair work: the penguins already placed are
    read back as givens on the next pass, and the solver builds the rest of the answer around
    them. That is the same givens logic that was added for the boards which start with a penguin
    already on them, doing a second job for free.
    """
    done = 0
    for r, c in solution:
        if (r, c) in bd.penguins:
            continue
        if not playable():
            print(f"    stopping after {done}: the game's screen is no longer in front",
                  flush=True)
            return done
        x, y = bd.centres[(r, c)]
        double_tap(x, y, f"penguin at row {r + 1}, column {c + 1}")
        done += 1
        time.sleep(PLACE_PAUSE)
    return done


def play_one(keep: str | None = None) -> str:
    """One pass: read whatever is on screen and do the one thing that fits it.

    Returns a word describing what happened and the frame it was decided from, so the caller can
    ask that same frame about the rank rather than taking a screenshot of its own - an extra
    capture is how the rank tracker came to count two promotions for one.

    Every branch either names what it is tapping or taps nothing.
    """
    if not ensure_game():
        return "lost the game", None
    focus = foreground()
    if not playable(focus):
        # The game's package is in front but not the game: an advertisement SDK has put a
        # full-screen activity on top. Shut it by its X if one can be found, otherwise Back.
        print(f"  an advert is up ({activity_of(focus)})", flush=True)
        # Back first, and the X only if Back will not do it. This order is the other way round
        # from how it was written, and the log is why: tapping an X at (672,548) on an AdMob
        # interstitial is what launched TikTok, which then took four Back presses and a
        # force-stop to get out of. Whether that X was mis-detected or was a decoy - the sort
        # that opens the store instead of closing the advert - Back cannot do either, so it is
        # the move to try first and the X is the fallback rather than the plan.
        back()
        time.sleep(1.8)
        if playable():
            return "backed out of an advert", None
        im = frame(keep)
        shut = close_button(im)
        if shut is not None:
            tap(shut[0], shut[1], "the advert's close button, Back having failed")
            time.sleep(2.0)
            return "closed an advert", im
        print("  Back did not shift it and no close button found; waiting", flush=True)
        time.sleep(2.5)
        return "waited out an advert", im
    im = frame(keep)

    # A dialog first. The board behind a YOU WIN sheet is not a board to be played.
    sheet = dialog_panel(im)
    if sheet is not None:
        go = menu_button(im)
        if go is not None:
            tap(go[0], go[1], "CONTINUE on a dialog")
            time.sleep(SETTLE + 1.5)
            return "continued", im
        print("  a dialog is up with no button found; pressing Back", flush=True)
        back()
        time.sleep(1.5)
        return "dismissed a dialog", im

    bd = B.read_board(im)
    if bd is not None:
        missing = bd.unreadable()
        if missing:
            # A board is there but not wholly legible - usually caught mid-animation. Say so and
            # look again rather than solving a board with holes in it.
            print(f"  {bd.rows}x{bd.cols} board, {len(missing)} cell(s) unreadable; waiting",
                  flush=True)
            time.sleep(SETTLE)
            return "unreadable", im
        print(f"  {bd.rows}x{bd.cols} board, {bd.region_count} colours, "
              f"{len(bd.penguins)} already placed: {bd}", flush=True)
        if bd.region_count != bd.rows:
            # Worth refusing rather than guessing: every board seen has one colour per row.
            print(f"  {bd.region_count} colours on a {bd.rows}-row board; not touching it",
                  flush=True)
            return "odd board", im
        solution = B.solve(bd)
        if solution is None:
            print("  no solution - the reading is probably wrong; leaving it alone", flush=True)
            return "unsolved", im
        print(f"  solution: {solution}", flush=True)
        placed = place_all(bd, solution)
        return ("solved" if placed else "already done"), im

    # No board. Either a menu, a dialog, or an advertisement.
    shut = close_button(im)
    if shut is not None:
        tap(shut[0], shut[1], "close an offer or dialog")
        time.sleep(1.5)
        return "closed", im
    go = menu_button(im)
    if go is not None:
        tap(go[0], go[1], "the menu's play button")
        time.sleep(SETTLE + 2.0)
        return "started", im
    # Nothing identifiable. Back is the only safe move, and it is also what dismisses the
    # interstitials this game shows between levels.
    print("  nothing recognised on screen; pressing Back", flush=True)
    back()
    time.sleep(2.0)
    return "backed out", im


def main() -> int:
    import fcntl

    handle = open("/tmp/pengudoku.lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another pengudoku driver already has the phone", flush=True)
        return 1
    handle.write(str(os.getpid()))
    handle.flush()

    args = [a for a in sys.argv[1:]]
    ranks_wanted = 0
    if "--ranks" in args:
        i = args.index("--ranks")
        ranks_wanted = int(args[i + 1])
        del args[i:i + 2]
    levels = int(args[0]) if args else 5
    keep_dir = args[1] if len(args) > 1 else None
    if keep_dir:
        os.makedirs(keep_dir, exist_ok=True)
    if ranks_wanted:
        print(f"stopping after {ranks_wanted} rank-up(s), or {levels} level(s)", flush=True)

    solved = 0
    barren = 0
    kept = 0
    ranks_up = 0
    rank_seen = None
    while solved < levels and barren < 12:
        keep = None
        if keep_dir:
            kept += 1
            keep = f"{keep_dir}/f{kept:03d}.png"
        what, im = play_one(keep)
        # The rank badge is only on the menu, so this is checked opportunistically rather than
        # waited for, and it is read from the frame the pass already took. It used to take a
        # screenshot of its own, which is how it came to claim two rank-ups for one promotion:
        # an extra capture can land in the middle of the rank-up animation, so the garbage shape
        # counted as one change and the settled badge as another.
        #
        # And a change has to be seen twice running before it is believed. Across 83 badge frames
        # of one run the reader produced exactly two shapes and exactly one change, so it is
        # steady when the screen is - but it is the moments when the screen is not steady that
        # this has twice got wrong.
        if ranks_wanted and im is not None:
            shape = rank_shape(im)
            if shape is not None:
                if rank_seen is None:
                    rank_seen = shape
                    pending, pending_seen = None, 0
                elif shape == rank_seen:
                    pending, pending_seen = None, 0
                elif shape == pending:
                    pending_seen += 1
                    if pending_seen >= 2:
                        rank_seen = shape
                        pending, pending_seen = None, 0
                        ranks_up += 1
                        print(f"  == rank went up ({ranks_up} of {ranks_wanted})", flush=True)
                        if ranks_up >= ranks_wanted:
                            print(f"reached the target rank after {solved} level(s)", flush=True)
                            return 0
                else:
                    pending, pending_seen = shape, 1
        if what == "solved":
            solved += 1
            barren = 0
            print(f"  == level {solved} of {levels} placed", flush=True)
            time.sleep(SETTLE + 1.5)
        elif what in ("started", "closed", "backed out", "unreadable", "already done"):
            barren += 1
        else:
            barren += 1
        if what == "lost the game":
            print("  could not get the game back in front; stopping", flush=True)
            break
    print(f"placed {solved} level(s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
