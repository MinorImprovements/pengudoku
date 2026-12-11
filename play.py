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
import progress as P  # noqa: E402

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

# Consecutive passes spent on an advert, so the driver knows when Back has had enough chances.
_ad_passes = 0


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
# How many consecutive passes may be spent on adverts before giving up. Generous, because a
# video advert runs for half a minute and arms its skip control part way through: waiting it out
# is the right behaviour, and the ordinary barren count ended a run that was doing just that.
AD_PATIENCE = 45
# How many passes of pressing Back before the game is simply restarted.
#
# Nothing on an advert is ever tapped. That is a policy, arrived at after trying the other way:
# the close control was hunted visually and the hunt was wrong on two of the four advertisement
# networks met. Tapping an X on an AdMob interstitial launched TikTok's signup form; a tap on
# another led to a Google Play install sheet; and on an AppLovin playable the detector picked the
# white headline "DIGITAL PACKS. REAL CARDS!" - large light letters on a dark background are
# exactly the pattern a close cross makes - and tapped it forty-five times.
#
# Restarting the game clears any advert, takes about six seconds, and cannot press the wrong
# thing. close_button is kept for what it is good for, which is dialogs inside the game, and for
# the record of what three real dismiss controls look like.
AD_BACK_TRIES = 3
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


_home_package: str | None = None
_home_looked_up = False

# Packages that are never the intruder, however they got in front. Checked as substrings so
# third-party launchers are covered too.
NEVER_STOP_HINTS = ("launcher", "systemui", "inputmethod", "permissioncontroller")


def home_package() -> str | None:
    """The launcher's package, asked of the phone once and remembered."""
    global _home_package, _home_looked_up
    if not _home_looked_up:
        _home_looked_up = True
        out = sh("shell", "cmd", "package", "resolve-activity", "--brief",
                 "-c", "android.intent.category.HOME")
        for line in out.splitlines():
            line = line.strip()
            if "/" in line and "." in line and " " not in line:
                _home_package = line.split("/")[0]
                break
    return _home_package


def intruder_to_stop(who: str | None, home: str | None) -> str | None:
    """The package it would be right to force-stop, or None to just launch the game.

    Separated out and tested, because getting this wrong is how a run ended: an advert launched
    Steam, Back dismissed it, and the home screen was left in front - so the driver force-stopped
    *the launcher*, on the reasoning that whatever is in front and is not the game must be an
    intruder. The launcher is not an intruder; it is where Back is supposed to land. Stopping it
    achieved nothing except that the relaunch failed and the run gave up with the phone sitting
    on somebody's store page.

    The home screen needs no eviction. It needs the game started on top of it.
    """
    if not who or who == GAME or "." not in who:
        return None
    if home and who == home:
        return None
    if any(hint in who.lower() for hint in NEVER_STOP_HINTS):
        return None
    return who


def ensure_game(tries: int = 4) -> bool:
    """Gets the game back in front, and refuses to do anything else until it is.

    Back first, because that is what dismisses an interstitial and what backs out of whatever an
    interstitial has launched. If Back will not do it - TikTok's signup took two presses and then
    sat on its splash screen - the intruder is stopped outright and the game relaunched. Stopping
    another app is heavy-handed, and it is still the gentlest thing that reliably works: the
    alternative is a driver tapping coordinates into a stranger's form.

    What it will not stop is the home screen - see intruder_to_stop.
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
        stop = intruder_to_stop(who, home_package())
        if stop:
            print(f"  stopping {stop} and relaunching the game", flush=True)
            sh("shell", "am", "force-stop", stop)
        else:
            print(f"  leaving {who} alone; just starting the game over it", flush=True)
        sh(
            "shell", "monkey", "-p", GAME,
            "-c", "android.intent.category.LAUNCHER", "1",
        )
        # Longer than it takes to start, because giving up here ends the run: the relaunch after
        # a force-stop has to load a Unity game from cold.
        time.sleep(8.0)
    return GAME in foreground()


# Where the rank badge sits: a cyan-to-blue rounded square in the top left with the rank
# number on it in white. The band is generous, and the word RANK above it is excluded by
# starting below it - those letters are white blobs too, at y=154 against the digit's y=194.
RANK_BAND = (0.26, 0.44, 0.068, 0.108)
RANK_GRID = 8


def rank_shape(im):
    """The rank number as a coarse bitmap, or None if the badge is not on screen.

    Kept because it is the thing that locates the badge, and because two tests pin down what it
    does and does not confuse for one. It is **not** what counts promotions any more - see
    RankTracker for that, and the comment there for why this could not carry the job.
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


# How far the progress bar must fall to mean the rank went up, and how many readings must agree.
#
# Promotions are counted off the bar rather than off the rank digit. The digit was tried first,
# twice, and is the wrong instrument:
#
#   * Sampling the glyph on an 8x8 grid is sub-pixel sensitive, and the badge does not render
#     identically on every screen. The *same* rank 6 digit reads as two shapes one bit apart -
#     0011110... on a level-complete sheet against 0001110... on the home menu. "Believe a
#     change only when two frames running agree" does not save it either, because the difference
#     is a property of which screen is up rather than a momentary wobble, so consecutive frames
#     of the same screen agree with each other perfectly. It declared a promotion twice in a
#     hundred levels while the bar climbed steadily from 25% to 53%, and the run stopped two
#     ranks short claiming it had arrived.
#   * Nothing about a digit's bitmap says which way the rank moved, so a misread counts as
#     progress just as readily as real progress does.
#
# The bar says both things plainly. Within a rank it only ever climbs, by about half a point a
# level; on promotion it wraps - measured 91.7% to 0.3% across the one real rank-up captured.
# A fall of 25 points is a hundred times the reading noise and cannot be anything else.
RANK_WRAP_DROP = 0.25
# Two readings, because a frame caught while the menu is animating in can measure a partial bar.
# Erring here costs an unnoticed promotion and some extra levels, which is the safe direction:
# the other way round stops a run early and reports a rank that was never reached.
RANK_WRAP_CONFIRM = 2


class RankTracker:
    """Counts promotions by watching the progress bar wrap from full back to empty.

    Fed every frame the driver already took; frames with no bar on them - every board, every
    advert - are simply not readings, and the state waits for the next menu.
    """

    def __init__(self) -> None:
        self.high: float | None = None   # the fullest the bar has been this rank
        self.promotions = 0
        self._low_readings = 0

    def update(self, im) -> bool:
        """True exactly once per promotion."""
        fill = P.rank_progress(im)
        if fill is None:
            return False
        if self.high is None or fill >= self.high:
            self.high = fill
            self._low_readings = 0
            return False
        if self.high - fill >= RANK_WRAP_DROP:
            self._low_readings += 1
            if self._low_readings >= RANK_WRAP_CONFIRM:
                self.high = fill
                self._low_readings = 0
                self.promotions += 1
                return True
            return False
        # A small dip: noise on the bar's last pixel, not a wrap.
        self._low_readings = 0
        return False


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
CLOSE_MAX_SIDE = 130
# How much of the middle must contrast with the chip around it.
CLOSE_CONTRAST_FLOOR = 0.10
# How dark a dark chip is, and how light a light one. The light figure is 190 rather than 215
# because the landscape skip pill measures 199 to 211 on its min channel - it is a translucent
# white over green artwork, not a flat white.
CLOSE_DARK = 110
CLOSE_LIGHT = 190
# Where a way out is allowed to be, as fractions of the screen - either top corner, and never
# the middle, where every advert keeps the button it wants pressed: SELECT, Install, Open App,
# PLAY NOW. Fractions rather than pixels because a video advert rotates the handset into
# landscape, so the screen is 2340x1080 and any remembered coordinate is in the wrong place.
CLOSE_RIGHT_X = 0.60
CLOSE_LEFT_X = 0.25
CLOSE_MAX_Y = 0.30


def _contrast_patch(im, cx, cy, bw, bh, want_light: bool) -> float:
    """How much of a blob's middle is the opposite brightness to the blob itself."""
    px = im.load()
    w, h = im.size
    r = max(3, min(bw, bh) // 4)
    seen = hit = 0
    for x in range(cx - r, cx + r + 1, 2):
        for y in range(cy - r, cy + r + 1, 2):
            if not (0 <= x < w and 0 <= y < h):
                continue
            seen += 1
            p = px[x, y]
            if want_light and min(p) > CLOSE_LIGHT:
                hit += 1
            elif not want_light and max(p) < CLOSE_DARK:
                hit += 1
    return hit / seen if seen else 0.0


def close_button(im):
    """The control that dismisses an advert, in whichever form this one has taken.

    Three have been met and they share nothing but shape and position:

      * Lords Mobile interstitial: a white cross on a near-black chip, (33,31,20), at
        (1016,153). The glyph is the light thing and its surround is dark.
      * Raid: Shadow Legends playable: a white circle with a dark arrow in it, at (94,178) -
        the top *left*. The chip is the light thing and the glyph inside it is dark.
      * A landscape video advert: a light pill, 88x76, with a dark skip glyph, at (2172,106),
        on bright green artwork - so no dark surround anywhere near it.

    Keying on any one of those misses the others. What they have in common is a small
    square-ish patch in a top corner whose middle contrasts with its surroundings, so both
    polarities are tried: light-on-dark and dark-on-light.

    Position is doing the safety work, as it has throughout. The middle of the screen is never
    considered, because that is where the advert keeps the button it wants pressed.
    """
    px = im.load()
    w, h = im.size
    best = None

    def consider(cx, cy, bw, bh, score):
        """Keeps the largest candidate in a top corner, not the highest.

        Selecting by height picked the R of the RAID logo - a 32x28 letter sitting on dark
        artwork, which passes the light-glyph-on-a-dark-chip test perfectly - over the 80x76
        circled arrow that actually dismisses the advert. A dismiss control is a chip you are
        meant to hit, so it is bigger than lettering, and size is the thing to prefer.
        """
        nonlocal best
        if cy > h * CLOSE_MAX_Y:
            return
        if not (cx > w * CLOSE_RIGHT_X or cx < w * CLOSE_LEFT_X):
            return
        area = bw * bh
        if best is None or area > best[2]:
            best = (cx, cy, area)

    # A light glyph with a dark surround: the X on its own chip.
    for x0, x1, y0, y1, _n in B.blobs(im, lambda p: min(p) > CLOSE_LIGHT, min_points=8):
        bw, bh = x1 - x0, y1 - y0
        if not (CLOSE_MIN_SIDE <= bw <= CLOSE_MAX_SIDE and CLOSE_MIN_SIDE <= bh <= CLOSE_MAX_SIDE):
            continue
        if abs(bw - bh) > 0.35 * max(bw, bh):
            continue
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        ring = []
        for dx in range(-bw, bw + 1, 4):
            for dy in (-bh - 6, bh + 6):
                x, y = cx + dx, cy + dy
                if 0 <= x < w and 0 <= y < h:
                    ring.append(px[x, y])
        if ring and sum(1 for p in ring if max(p) < CLOSE_DARK) / len(ring) >= 0.6:
            consider(cx, cy, bw, bh, "light glyph on a dark chip")
            continue
        # Or a light chip with a dark glyph inside it: the circled arrow, the skip pill.
        if _contrast_patch(im, cx, cy, bw, bh, want_light=False) >= CLOSE_CONTRAST_FLOOR:
            consider(cx, cy, bw, bh, "dark glyph on a light chip")
    return None if best is None else (best[0], best[1])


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
        # full-screen activity on top. Back, and failing that restart the game. Nothing on an
        # advert is tapped, and no screenshot is even taken of one - there is nothing to decide.
        print(f"  an advert is up ({activity_of(focus)})", flush=True)
        global _ad_passes
        _ad_passes += 1
        back()
        time.sleep(1.8)
        if playable():
            _ad_passes = 0
            return "backed out of an advert", None
        if _ad_passes >= AD_BACK_TRIES:
            # Nothing on an advert gets tapped. Restarting the game clears any of them, takes
            # about six seconds, and cannot press the wrong thing - and progress survives it,
            # which was established the first time TikTok had to be forced off the screen.
            print(f"  Back has not shifted it in {_ad_passes} passes; "
                  f"restarting the game instead of tapping the advert", flush=True)
            sh("shell", "am", "force-stop", GAME)
            time.sleep(1.5)
            sh("shell", "monkey", "-p", GAME,
               "-c", "android.intent.category.LAUNCHER", "1")
            time.sleep(6.0)
            _ad_passes = 0
            return "restarted past an advert", None
        print("  Back did not shift it; waiting", flush=True)
        time.sleep(2.5)
        return "waited out an advert", None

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
    ad_passes = 0
    kept = 0
    ranks = RankTracker()
    while solved < levels and barren < 12:
        keep = None
        if keep_dir:
            kept += 1
            keep = f"{keep_dir}/f{kept:03d}.png"
        what, im = play_one(keep)
        # The progress bar is only on the menu, so this is checked opportunistically rather than
        # waited for, and it is read from the frame the pass already took. Taking a screenshot of
        # its own is how an earlier version came to claim two promotions for one: an extra
        # capture can land in the middle of the rank-up animation.
        #
        # Every reading is logged, with the clock and the levels placed so far, because what a
        # level is worth is not constant and is not visible anywhere in the game: one stretch
        # filled the bar at 0.9 points a level and the next sixty managed 0.08 each. Reading the
        # bar off saved frames afterwards cannot answer it - a level has to be *counted* to be
        # divided by, and only this loop knows how many have been placed. See rank_rate.py.
        if im is not None:
            fill = P.rank_progress(im)
            if fill is not None:
                print(f"  bar {fill:.2%} after {solved} level(s) "
                      f"at {time.strftime('%H:%M:%S')}", flush=True)
        if ranks_wanted and im is not None:
            if ranks.update(im):
                print(f"  == rank went up, the bar started again "
                      f"({ranks.promotions} of {ranks_wanted})", flush=True)
                if ranks.promotions >= ranks_wanted:
                    print(f"reached the target rank after {solved} level(s)", flush=True)
                    return 0
        if what == "solved":
            solved += 1
            barren = 0
            ad_passes = 0
            print(f"  == level {solved} of {levels} placed", flush=True)
            time.sleep(SETTLE + 1.5)
        elif what in ("closed an advert", "backed out of an advert", "waited out an advert",
                      "restarted past an advert"):
            # Adverts get their own, far longer allowance. A video advert runs for fifteen or
            # thirty seconds and its skip control only arms part way through, so waiting is the
            # correct behaviour rather than a sign of being stuck - and a run was ended by the
            # ordinary barren count while the driver was doing exactly the right thing.
            ad_passes += 1
            if ad_passes >= AD_PATIENCE:
                print(f"  {ad_passes} passes on adverts with no play; stopping", flush=True)
                break
        else:
            barren += 1
            ad_passes = 0
        if what == "lost the game":
            print("  could not get the game back in front; stopping", flush=True)
            break
    print(f"placed {solved} level(s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
